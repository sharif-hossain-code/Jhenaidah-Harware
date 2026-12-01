"""Session authentication: ``/api/v1/auth/``.

The browser talks to the API through the Next.js same-origin proxy, so the
Django session cookie (HttpOnly) and CSRF cookie are first-party. Unsafe
requests must send the CSRF token in ``X-CSRFToken`` (ADR-0004).
"""

from __future__ import annotations

from typing import Any

from django.conf import settings
from django.contrib.auth import (
    authenticate,
    get_user_model,
    login,
    logout,
    password_validation,
    update_session_auth_hash,
)
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.utils.decorators import method_decorator
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from django.views.decorators.csrf import csrf_protect, ensure_csrf_cookie
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.access.services import get_grants
from apps.audit.services import record_event
from apps.organizations.models import Branch, Warehouse

User = get_user_model()


def _validate_new_password(password: str, user: Any) -> None:
    try:
        password_validation.validate_password(password, user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({"new_password": list(exc.messages)}) from exc


# --- Serializers ---------------------------------------------------------------


class LoginSerializer(serializers.Serializer[Any]):
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(trim_whitespace=False, style={"input_type": "password"})


class PasswordChangeSerializer(serializers.Serializer[Any]):
    current_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)


class PasswordResetRequestSerializer(serializers.Serializer[Any]):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer[Any]):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(trim_whitespace=False)


def serialize_me(user: Any) -> dict[str, Any]:
    """The signed-in user, their organization and effective permissions by scope.

    The frontend uses this only to decide what to show. Every endpoint enforces
    permissions again on the backend.
    """
    grants = get_grants(user)
    branches = {b.id: b for b in Branch.objects.filter(id__in=grants.by_branch.keys())}
    warehouses = {w.id: w for w in Warehouse.objects.filter(id__in=grants.by_warehouse.keys())}
    org = user.organization
    return {
        "id": str(user.id),
        "username": user.username,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "email": user.email,
        "preferred_language": user.preferred_language,
        "organization": (
            {
                "id": str(org.id),
                "name": org.name,
                "currency": org.currency,
                "time_zone": org.time_zone,
            }  # fmt: skip
            if org
            else None
        ),
        "permissions": {
            "organization": sorted(grants.organization_wide),
            "branches": [
                {
                    "id": str(bid),
                    "code": branches[bid].code,
                    "name": branches[bid].name,
                    "permissions": sorted(codes),
                }  # fmt: skip
                for bid, codes in grants.by_branch.items()
                if bid in branches
            ],
            "warehouses": [
                {
                    "id": str(wid),
                    "code": warehouses[wid].code,
                    "name": warehouses[wid].name,
                    "permissions": sorted(codes),
                }  # fmt: skip
                for wid, codes in grants.by_warehouse.items()
                if wid in warehouses
            ],
        },
    }


_ME_SCHEMA = inline_serializer(
    "Me",
    {
        "id": serializers.UUIDField(),
        "username": serializers.CharField(),
        "organization": serializers.DictField(allow_null=True),
        "permissions": serializers.DictField(),
    },
)

# --- Views ---------------------------------------------------------------------


@method_decorator(ensure_csrf_cookie, name="get")
class CsrfView(APIView):
    """Sets the ``csrftoken`` cookie. Call once before the first unsafe request."""

    permission_classes = [AllowAny]

    @extend_schema(responses={204: None})
    def get(self, request: Request) -> Response:
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")  # CSRF even when anonymous
class LoginView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(request=LoginSerializer, responses={200: _ME_SCHEMA})
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data["username"]
        user = authenticate(
            request._request, username=username, password=serializer.validated_data["password"]
        )
        if user is None:
            known = User.objects.filter(username=username).first()
            record_event(
                "auth.login_failed", actor_label=username[:150], request=request,
                organization_id=getattr(known, "organization_id", None),
            )  # fmt: skip
            return Response(
                {
                    "error": {
                        "code": "invalid_credentials",
                        "message": "Incorrect username or password.",
                        "details": None,
                        "request_id": getattr(request, "request_id", None),
                    }
                },  # fmt: skip
                status=status.HTTP_400_BAD_REQUEST,
            )
        login(request._request, user)  # rotates the session key
        record_event("auth.login", actor=user, request=request)
        return Response(serialize_me(user))


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses={204: None})
    def post(self, request: Request) -> Response:
        record_event("auth.logout", actor=request.user, request=request)
        logout(request._request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: _ME_SCHEMA})
    def get(self, request: Request) -> Response:
        return Response(serialize_me(request.user))


class PasswordChangeView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password"

    @extend_schema(request=PasswordChangeSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user: Any = request.user
        if not user.check_password(serializer.validated_data["current_password"]):
            raise serializers.ValidationError(
                {"current_password": ["Your current password is incorrect."]}
            )
        _validate_new_password(serializer.validated_data["new_password"], user)
        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        update_session_auth_hash(request._request, user)  # keep this session, end others
        record_event("auth.password_changed", actor=user, entity=user, request=request)
        return Response(status=status.HTTP_204_NO_CONTENT)


@method_decorator(csrf_protect, name="dispatch")  # CSRF even when anonymous
class PasswordResetRequestView(APIView):
    """Always answers 202 so the endpoint cannot be used to discover accounts."""

    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password"

    @extend_schema(request=PasswordResetRequestSerializer, responses={202: None})
    def post(self, request: Request) -> Response:
        serializer = PasswordResetRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"]
        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if user is not None and user.has_usable_password():
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            link = f"{settings.FRONTEND_URL}/reset-password?uid={uid}&token={token}"
            send_mail(
                subject="Reset your Jhenaidah password",
                message=(
                    "Someone asked to reset the password for your account.\n\n"
                    f"Use this link within {settings.PASSWORD_RESET_TIMEOUT // 3600} hours:\n"
                    f"{link}\n\nIf this wasn't you, you can ignore this email."
                ),
                from_email=None,
                recipient_list=[user.email],
            )
            record_event(
                "auth.password_reset_requested",
                actor_label=user.username,
                organization_id=user.organization_id,
                entity=user,
                request=request,
            )
        return Response(status=status.HTTP_202_ACCEPTED)


@method_decorator(csrf_protect, name="dispatch")  # CSRF even when anonymous
class PasswordResetConfirmView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "password"

    @extend_schema(request=PasswordResetConfirmSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        user = None
        try:
            pk = force_str(urlsafe_base64_decode(data["uid"]))
            user = User.objects.filter(pk=pk, is_active=True).first()
        except (ValueError, DjangoValidationError):
            user = None
        if user is None or not default_token_generator.check_token(user, data["token"]):
            raise serializers.ValidationError(
                {"token": ["This reset link is invalid or has expired."]}
            )
        _validate_new_password(data["new_password"], user)
        user.set_password(data["new_password"])
        user.save(update_fields=["password"])  # also invalidates the token
        record_event(
            "auth.password_reset_completed",
            actor_label=user.username,
            organization_id=user.organization_id,
            entity=user,
            request=request,
        )
        return Response(status=status.HTTP_204_NO_CONTENT)
