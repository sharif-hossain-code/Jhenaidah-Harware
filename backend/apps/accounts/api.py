"""Staff user administration: ``/api/v1/users/``."""

from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model, password_validation
from django.db.models import Q, QuerySet
from rest_framework import mixins, serializers, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated

from apps.access.api import ensure_no_escalation
from apps.access.permissions import ActionPermission, current_org_id
from apps.access.services import get_grants
from apps.audit.services import diff, record_event

from .models import User

UserModel = get_user_model()


class UserSerializer(serializers.ModelSerializer[User]):
    password = serializers.CharField(
        write_only=True, required=False, style={"input_type": "password"}, trim_whitespace=False
    )

    class Meta:
        model = User
        fields = [
            "id", "username", "first_name", "last_name", "email", "phone",
            "preferred_language", "is_active", "last_login", "date_joined", "password",
        ]  # fmt: skip
        read_only_fields = ["id", "last_login", "date_joined"]

    def validate_username(self, value: str) -> str:
        qs = UserModel.objects.filter(username__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("This username is taken.")
        return value

    def validate_email(self, value: str) -> str:
        value = value.strip()
        if not value:
            return value
        qs = UserModel.objects.filter(email__iexact=value)
        if self.instance is not None:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("This email is already used by another user.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        password = attrs.get("password")
        if self.instance is None and not password:
            raise serializers.ValidationError({"password": "A password is required."})
        if password:
            candidate = self.instance or User(
                username=attrs.get("username", ""), email=attrs.get("email", "")
            )
            try:
                password_validation.validate_password(password, candidate)
            except Exception as exc:  # django ValidationError
                raise serializers.ValidationError({"password": list(exc.messages)}) from exc  # type: ignore[attr-defined]
        return attrs

    def create(self, validated_data: dict[str, Any]) -> User:
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user

    def update(self, instance: User, validated_data: dict[str, Any]) -> User:
        password = validated_data.pop("password", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class UserViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[User],
):
    """Users are deactivated with ``is_active=false``, never deleted."""

    serializer_class = UserSerializer
    queryset = User.objects.none()  # for schema generation; see get_queryset
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "users.view",
        "retrieve": "users.view",
        "create": "users.manage",
        "update": "users.manage",
        "partial_update": "users.manage",
    }
    organization_wide_actions = set(action_permissions)

    def get_queryset(self) -> QuerySet[User]:
        qs = User.objects.filter(organization_id=current_org_id(self.request))
        search = self.request.query_params.get("search", "").strip()
        if search:
            qs = qs.filter(
                Q(username__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(email__icontains=search)
            )
        active = self.request.query_params.get("is_active")
        if active in ("true", "false"):
            qs = qs.filter(is_active=active == "true")
        return qs.order_by("username")

    def perform_create(self, serializer: Any) -> None:
        user = serializer.save(organization_id=current_org_id(self.request))
        record_event(
            "user.created", actor=self.request.user, entity=user, request=self.request,
            metadata={"username": user.username},
        )  # fmt: skip

    def perform_update(self, serializer: Any) -> None:
        target: User = serializer.instance
        actor = self.request.user
        if target.pk == actor.pk and serializer.validated_data.get("is_active") is False:
            raise PermissionDenied("You cannot deactivate your own account.")
        if target.pk != actor.pk:
            # Managing someone who holds more than you would be a privilege escalation
            # (for example resetting the owner's password).
            ensure_no_escalation(actor, get_grants(target).all_codes())
        before = UserSerializer(target).data
        password_changed = bool(serializer.validated_data.get("password"))
        user = serializer.save()
        changes = diff(before, serializer.data)
        action = "user.updated"
        if "is_active" in changes:
            action = "user.deactivated" if not user.is_active else "user.reactivated"
        record_event(
            action, actor=actor, entity=user, request=self.request,
            metadata={"changes": changes, "password_reset_by_admin": password_changed},
        )  # fmt: skip
