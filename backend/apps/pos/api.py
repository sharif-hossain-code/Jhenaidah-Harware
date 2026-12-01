"""POS API: registers, register sessions (open, cash in/out, close, report) and
manager approvals at the till. Everything is scoped to the register's branch."""

from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, extend_schema_field, inline_serializer
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.access.permissions import ActionPermission, current_org_id, require_scope
from apps.access.services import has_permission, scoped_branches
from apps.audit.services import diff, record_event
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.organizations.models import Branch, Warehouse

from . import approvals, services
from .models import CashMovement, Register, RegisterSession, SessionStatus


def _name(user: Any) -> str | None:
    return None if user is None else (user.get_full_name() or user.get_username())


def amount_field(**kwargs: Any) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=14, decimal_places=2, **kwargs)


# --- Registers ---------------------------------------------------------------------


class RegisterSerializer(serializers.ModelSerializer[Register]):
    branch = OrganizationScopedPKField(queryset=Branch.objects.all())
    warehouse = OrganizationScopedPKField(queryset=Warehouse.objects.all())
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    open_session = serializers.SerializerMethodField()

    class Meta:
        model = Register
        fields = [
            "id",
            "code",
            "name",
            "branch",
            "branch_code",
            "warehouse",
            "warehouse_code",
            "is_active",
            "open_session",
        ]

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_open_session(self, obj: Register) -> dict[str, Any] | None:
        session = next((s for s in obj.sessions.all() if s.status == SessionStatus.OPEN), None)
        if session is None:
            return None
        return {
            "id": str(session.pk),
            "number": session.number,
            "opened_by": _name(session.opened_by),
            "opened_at": session.opened_at,
        }

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        branch = attrs.get("branch") or getattr(self.instance, "branch", None)
        warehouse = attrs.get("warehouse") or getattr(self.instance, "warehouse", None)
        if warehouse is not None and branch is not None and warehouse.branch_id != branch.pk:
            raise serializers.ValidationError(
                {"warehouse": "Choose a warehouse that belongs to this branch."}
            )
        code = attrs.get("code")
        if code is not None:
            org_id = current_org_id(self.context["request"])
            clash = Register.objects.filter(organization_id=org_id, code__iexact=code.strip())
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError({"code": "A register with this code exists."})
            attrs["code"] = code.strip().upper()
        return attrs


class RegisterViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[Register],
):
    """Tills. Listed for people who can open a register (or manage them) in the branch."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "pos.open_register",
        "retrieve": "pos.open_register",
        "create": "pos.manage",
        "update": "pos.manage",
        "partial_update": "pos.manage",
    }
    serializer_class = RegisterSerializer
    queryset = Register.objects.none()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def get_queryset(self) -> QuerySet[Register]:
        user = self.request.user
        branches = scoped_branches(user, "pos.open_register").values("id")
        managed = scoped_branches(user, "pos.manage").values("id")
        qs = (
            Register.objects.filter(organization_id=current_org_id(self.request))
            .filter(branch_id__in=branches.union(managed))
            .select_related("branch", "warehouse")
            .prefetch_related("sessions__opened_by")
        )
        branch = uuid_param(self.request, "branch")
        if branch:
            qs = qs.filter(branch_id=branch)
        if self.request.query_params.get("active") == "true":
            qs = qs.filter(is_active=True)
        return qs

    def perform_create(self, serializer: Any) -> None:
        require_scope(self.request.user, "pos.manage", branch=serializer.validated_data["branch"])
        register = serializer.save(organization_id=current_org_id(self.request))
        record_event(
            "register.created",
            actor=self.request.user,
            entity=register,
            branch_id=register.branch_id,
            request=self.request,
            metadata={"code": register.code},
        )

    def perform_update(self, serializer: Any) -> None:
        instance = serializer.instance
        require_scope(self.request.user, "pos.manage", branch=instance.branch)
        target = serializer.validated_data.get("branch")
        if target is not None:
            require_scope(self.request.user, "pos.manage", branch=target)
        before = {f: getattr(instance, f) for f in ("code", "name", "is_active")}
        register = serializer.save()
        record_event(
            "register.updated",
            actor=self.request.user,
            entity=register,
            branch_id=register.branch_id,
            request=self.request,
            metadata={"changes": diff(before, register)},
        )


# --- Sessions ----------------------------------------------------------------------


class CashMovementSerializer(serializers.ModelSerializer[CashMovement]):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    created_by = serializers.SerializerMethodField()
    approved_by = serializers.SerializerMethodField()

    class Meta:
        model = CashMovement
        fields = [
            "id",
            "kind",
            "kind_label",
            "amount",
            "reason",
            "created_by",
            "approved_by",
            "created_at",
        ]

    def get_created_by(self, obj: CashMovement) -> str | None:
        return _name(obj.created_by)

    def get_approved_by(self, obj: CashMovement) -> str | None:
        return _name(obj.approved_by)


class SessionSerializer(serializers.ModelSerializer[RegisterSession]):
    register_code = serializers.CharField(source="register.code", read_only=True)
    register_name = serializers.CharField(source="register.name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    warehouse = serializers.UUIDField(source="register.warehouse_id", read_only=True)
    warehouse_code = serializers.CharField(source="register.warehouse.code", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    opened_by = serializers.SerializerMethodField()
    opened_by_id = serializers.UUIDField(read_only=True)
    closed_by = serializers.SerializerMethodField()

    class Meta:
        model = RegisterSession
        fields = [
            "id",
            "number",
            "register",
            "register_code",
            "register_name",
            "branch",
            "branch_code",
            "warehouse",
            "warehouse_code",
            "status",
            "status_label",
            "opened_by",
            "opened_by_id",
            "opened_at",
            "opening_float",
            "closed_by",
            "closed_at",
            "expected_cash",
            "counted_cash",
            "difference",
            "closing_note",
        ]
        read_only_fields = fields

    def get_opened_by(self, obj: RegisterSession) -> str | None:
        return _name(obj.opened_by)

    def get_closed_by(self, obj: RegisterSession) -> str | None:
        return _name(obj.closed_by)


class OpenSessionSerializer(serializers.Serializer[Any]):
    register = OrganizationScopedPKField(queryset=Register.objects.select_related("branch"))
    opening_float = amount_field(min_value=0)


class CloseSessionSerializer(serializers.Serializer[Any]):
    counted_cash = amount_field(min_value=0)
    note = serializers.CharField(required=False, allow_blank=True, max_length=500)


class CashInputSerializer(serializers.Serializer[Any]):
    kind = serializers.ChoiceField(choices=["paid_in", "paid_out"])
    amount = amount_field()
    reason = serializers.CharField(max_length=200)
    approval = serializers.CharField(required=False, allow_blank=True)


ReportSerializer = inline_serializer(
    "RegisterSessionReport",
    {
        "session": SessionSerializer(),
        "summary": serializers.DictField(),
        "cash_movements": CashMovementSerializer(many=True),
        "counted_cash": serializers.CharField(allow_null=True),
        "difference": serializers.CharField(allow_null=True),
    },
)


class RegisterSessionViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[RegisterSession]
):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "sales.view",
        "retrieve": "sales.view",
        "report": "sales.view",
        "open": "pos.open_register",
        "current": "pos.open_register",
        "close": "pos.close_register",
        "cash": "sales.create",
    }
    serializer_class = SessionSerializer
    queryset = RegisterSession.objects.none()

    def get_queryset(self) -> QuerySet[RegisterSession]:
        user = self.request.user
        code = (
            "pos.open_register"
            if self.action in ("open", "current", "close", "cash")
            else ("sales.view")
        )
        qs = RegisterSession.objects.filter(
            organization_id=current_org_id(self.request),
            branch_id__in=scoped_branches(user, code).values("id"),
        ).select_related("register__warehouse", "branch", "opened_by", "closed_by")
        if self.action == "list":
            for name in ("branch", "register"):
                value = uuid_param(self.request, name)
                if value:
                    qs = qs.filter(**{f"{name}_id": value})
            status = self.request.query_params.get("status")
            if status:
                qs = qs.filter(status=status)
        return qs

    def _audit(self, session: RegisterSession, event: str, metadata: dict[str, Any]) -> None:
        record_event(
            f"register_session.{event}",
            actor=self.request.user,
            entity=session,
            branch_id=session.branch_id,
            request=self.request,
            metadata=metadata,
        )

    @extend_schema(request=OpenSessionSerializer, responses={201: SessionSerializer})
    @action(detail=False, methods=["post"])
    def open(self, request: Request) -> Response:
        body = OpenSessionSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        register = body.validated_data["register"]
        require_scope(request.user, "pos.open_register", branch=register.branch)
        session = services.open_session(
            register=register, user=request.user, opening_float=body.validated_data["opening_float"]
        )
        self._audit(
            session,
            "opened",
            {"register": register.code, "opening_float": str(session.opening_float)},
        )
        return Response(SessionSerializer(self.get_queryset().get(pk=session.pk)).data, status=201)

    @extend_schema(responses={200: SessionSerializer, 204: None})
    @action(detail=False, methods=["get"])
    def current(self, request: Request) -> Response:
        """The caller's own open session, if any."""
        session = (
            self.get_queryset()
            .filter(opened_by_id=request.user.pk, status=SessionStatus.OPEN)
            .first()
        )
        if session is None:
            return Response(status=204)
        return Response(SessionSerializer(session).data)

    @extend_schema(request=CloseSessionSerializer, responses=ReportSerializer)
    @action(detail=True, methods=["post"])
    def close(self, request: Request, pk: Any = None) -> Response:
        session = self.get_object()
        require_scope(request.user, "pos.close_register", branch=session.branch)
        if session.opened_by_id != request.user.pk and not has_permission(
            request.user, "pos.manage", branch=session.branch
        ):
            raise PermissionDenied("Only the cashier or a manager can close this register.")
        body = CloseSessionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        session = services.close_session(
            session=session,
            user=request.user,
            counted_cash=body.validated_data["counted_cash"],
            note=body.validated_data.get("note", ""),
        )
        self._audit(
            session,
            "closed",
            {
                "expected_cash": str(session.expected_cash),
                "counted_cash": str(session.counted_cash),
                "difference": str(session.difference),
            },
        )
        return Response(_report(session))

    @extend_schema(responses=ReportSerializer)
    @action(detail=True, methods=["get"])
    def report(self, request: Request, pk: Any = None) -> Response:
        """Cash reconciliation: expected cash from records against the count."""
        return Response(_report(self.get_object()))

    @extend_schema(request=CashInputSerializer, responses={201: CashMovementSerializer})
    @action(detail=True, methods=["post"])
    def cash(self, request: Request, pk: Any = None) -> Response:
        """Cash paid into or out of the drawer (needs ``pos.cash_adjustment`` or approval)."""
        session = self.get_object()
        body = CashInputSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        data = body.validated_data
        approver = approvals.authorizer(
            request.user, "pos.cash_adjustment", session.branch, data.get("approval")
        )
        movement = services.record_cash_movement(
            session=session,
            user=request.user,
            approver=approver,
            kind=data["kind"],
            amount=data["amount"],
            reason=data["reason"],
        )
        self._audit(
            session,
            "cash_" + data["kind"],
            {
                "amount": str(movement.amount),
                "reason": movement.reason,
                "approved_by": approver.get_username(),
            },
        )
        return Response(CashMovementSerializer(movement).data, status=201)


def _report(session: RegisterSession) -> dict[str, Any]:
    session = RegisterSession.objects.select_related(
        "register__warehouse", "branch", "opened_by", "closed_by"
    ).get(pk=session.pk)
    summary = services.summarize(session)
    counted = session.counted_cash
    return {
        "session": SessionSerializer(session).data,
        "summary": summary.as_dict(),
        "cash_movements": CashMovementSerializer(
            session.cash_movements.select_related("created_by", "approved_by"), many=True
        ).data,
        "counted_cash": None if counted is None else str(counted),
        "difference": None if counted is None else str(counted - summary.expected_cash),
    }


# --- Approvals ---------------------------------------------------------------------


class ApprovalInputSerializer(serializers.Serializer[Any]):
    permission = serializers.ChoiceField(choices=sorted(approvals.APPROVABLE))
    branch = OrganizationScopedPKField(queryset=Branch.objects.all())
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(max_length=200, trim_whitespace=False)


class ApprovalView(APIView):
    """A manager approves one action on the caller's till. Rate-limited like sign-in."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"post": "sales.create"}
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    @extend_schema(
        request=ApprovalInputSerializer,
        responses=inline_serializer(
            "PosApproval",
            {
                "token": serializers.CharField(),
                "approved_by": serializers.CharField(),
                "permission": serializers.CharField(),
                "expires_in": serializers.IntegerField(),
            },
        ),
    )
    def post(self, request: Request) -> Response:
        body = ApprovalInputSerializer(data=request.data, context={"request": request})
        body.is_valid(raise_exception=True)
        data = body.validated_data
        require_scope(request.user, "sales.create", branch=data["branch"])
        token, approver = approvals.grant(
            cashier=request.user,
            username=data["username"],
            password=data["password"],
            permission=data["permission"],
            branch=data["branch"],
            request=request,
        )
        return Response(
            {
                "token": token,
                "approved_by": _name(approver),
                "permission": data["permission"],
                "expires_in": approvals.MAX_AGE_SECONDS,
            }
        )
