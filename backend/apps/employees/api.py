"""Employees, shifts, attendance, leave and payroll records (Phase 9). See ``services``."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from django.db.models import Prefetch, Q, QuerySet
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_view
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access.permissions import ActionPermission, current_org_id
from apps.access.services import has_permission, scoped_branches
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.organizations.models import Branch

from . import services
from .models import (
    Attendance,
    AttendanceStatus,
    BranchAssignment,
    Compensation,
    CompensationLine,
    Department,
    Employee,
    LeaveRequest,
    LeaveType,
    PayComponent,
    PayrollRun,
    Payslip,
    Shift,
)


def _name(user: Any) -> str | None:
    return (user.get_full_name() or user.username) if user else None


# --- Departments --------------------------------------------------------------------


class DepartmentSerializer(serializers.ModelSerializer[Department]):
    class Meta:
        model = Department
        fields = ["id", "code", "name", "is_active"]
        read_only_fields = ["id"]


class DepartmentViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin,
    viewsets.GenericViewSet[Department],
):  # fmt: skip
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "employees.view", "create": "employees.manage",
                          "partial_update": "employees.manage"}  # fmt: skip
    organization_wide_actions = {"create", "partial_update"}
    serializer_class = DepartmentSerializer
    queryset = Department.objects.none()
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self) -> QuerySet[Department]:
        return Department.objects.filter(organization_id=current_org_id(self.request))

    def perform_create(self, serializer: Any) -> None:
        org = current_org_id(self.request)
        if Department.objects.filter(
            organization_id=org, code__iexact=serializer.validated_data["code"]
        ).exists():
            raise services.HRConflict("That code is taken.", "duplicate_code")
        serializer.save(organization_id=org)


# --- Employees ----------------------------------------------------------------------


class AssignmentSerializer(serializers.ModelSerializer[BranchAssignment]):
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    branch_name = serializers.CharField(source="branch.name", read_only=True)

    class Meta:
        model = BranchAssignment
        fields = ["id", "branch", "branch_code", "branch_name", "primary", "starts_on",
                  "ends_on"]  # fmt: skip
        read_only_fields = fields


class EmployeeSerializer(serializers.ModelSerializer[Employee]):
    """Personal details are added only for ``employees.manage`` (see the view)."""

    status_label = serializers.CharField(source="get_status_display", read_only=True)
    department_name = serializers.CharField(source="department.name", read_only=True,
                                            default=None)  # fmt: skip
    username = serializers.CharField(source="user.username", read_only=True, default=None)
    branches = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = ["id", "number", "full_name", "full_name_ar", "job_title", "department",
                  "department_name", "phone", "email", "hire_date", "end_date", "status",
                  "status_label", "user", "username", "branches"]  # fmt: skip
        read_only_fields = fields

    def get_branches(self, obj: Employee) -> list[dict[str, Any]]:
        rows = [a for a in obj.assignments.all() if a.ends_on is None]
        return AssignmentSerializer(rows, many=True).data  # type: ignore[return-value]


class EmployeePersonalSerializer(EmployeeSerializer):
    class Meta(EmployeeSerializer.Meta):
        fields = [*EmployeeSerializer.Meta.fields, *services.PERSONAL_FIELDS]
        read_only_fields = fields


class EmployeeWriteSerializer(serializers.ModelSerializer[Employee]):
    department = OrganizationScopedPKField(queryset=Department.objects.all(), required=False,
                                           allow_null=True)  # fmt: skip
    branch = OrganizationScopedPKField(queryset=Branch.objects.all(), write_only=True,
                                       required=False)  # fmt: skip

    class Meta:
        model = Employee
        fields = ["full_name", "full_name_ar", "job_title", "department", "phone", "email",
                  "hire_date", "user", "branch", *services.PERSONAL_FIELDS]  # fmt: skip
        extra_kwargs = {"user": {"required": False, "allow_null": True}}

    def validate_user(self, value: Any) -> Any:
        org = current_org_id(self.context["request"])
        if value is not None and value.organization_id != org:
            raise serializers.ValidationError("Unknown user.")
        taken = Employee.objects.filter(user=value)
        if self.instance is not None:
            taken = taken.exclude(pk=self.instance.pk)
        if value is not None and taken.exists():
            raise serializers.ValidationError("That login belongs to another employee.")
        return value


class BranchAssignInputSerializer(serializers.Serializer[Any]):
    branch = OrganizationScopedPKField(queryset=Branch.objects.all())
    starts_on = serializers.DateField()
    primary = serializers.BooleanField(default=True)


class EndAssignmentInputSerializer(serializers.Serializer[Any]):
    assignment = serializers.UUIDField()
    ends_on = serializers.DateField()


class LeftInputSerializer(serializers.Serializer[Any]):
    end_date = serializers.DateField()


class CompensationLineSerializer(serializers.ModelSerializer[CompensationLine]):
    code = serializers.CharField(source="component.code", read_only=True)
    name = serializers.CharField(source="component.name", read_only=True)
    kind = serializers.CharField(source="component.kind", read_only=True)

    class Meta:
        model = CompensationLine
        fields = ["component", "code", "name", "kind", "amount"]
        read_only_fields = fields


class CompensationSerializer(serializers.ModelSerializer[Compensation]):
    lines = CompensationLineSerializer(many=True, read_only=True)
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = Compensation
        fields = ["id", "starts_on", "base_salary", "commission_rate", "note", "lines",
                  "created_by_name", "created_at"]  # fmt: skip
        read_only_fields = fields

    def get_created_by_name(self, obj: Compensation) -> str | None:
        return _name(obj.created_by)


class PayLineInputSerializer(serializers.Serializer[Any]):
    component = serializers.UUIDField()
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)


class CompensationInputSerializer(serializers.Serializer[Any]):
    starts_on = serializers.DateField()
    base_salary = serializers.DecimalField(max_digits=14, decimal_places=2)
    commission_rate = serializers.DecimalField(max_digits=5, decimal_places=2, default=Decimal(0))
    note = serializers.CharField(required=False, allow_blank=True, default="")
    lines = PayLineInputSerializer(many=True, required=False, default=list)


EMPLOYEE_FILTERS = [
    OpenApiParameter("q", str),
    OpenApiParameter("branch", str),
    OpenApiParameter("status", str),
    OpenApiParameter("department", str),
]


@extend_schema_view(list=extend_schema(parameters=EMPLOYEE_FILTERS))
class EmployeeViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
    mixins.UpdateModelMixin, viewsets.GenericViewSet[Employee],
):  # fmt: skip
    """Branch staff see the employees of their branches without personal details; HR
    (``employees.manage``) sees everything but pay; pay needs ``payroll.view``."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {
        "list": "employees.view", "retrieve": "employees.view", "create": "employees.manage",
        "partial_update": "employees.manage", "assign": "employees.manage",
        "end_assignment": "employees.manage", "left": "employees.manage",
        "assignments": "employees.view", "pay": "payroll.view", "set_pay": "payroll.manage",
    }  # fmt: skip
    organization_wide_actions = {"create", "partial_update", "assign", "end_assignment", "left",
                                 "pay", "set_pay"}  # fmt: skip
    queryset = Employee.objects.none()
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self) -> QuerySet[Employee]:
        qs = services.visible_employees(self.request.user, "employees.view")
        qs = qs.select_related("department", "user").prefetch_related(
            Prefetch("assignments", BranchAssignment.objects.select_related("branch"))
        )
        if self.action != "list":
            return qs
        p = self.request.query_params
        if p.get("q"):
            term = p["q"].strip()
            qs = qs.filter(
                Q(full_name__icontains=term)
                | Q(number__icontains=term)
                | Q(full_name_ar__icontains=term)
                | Q(job_title__icontains=term)
            )
        if p.get("status"):
            qs = qs.filter(status=p["status"])
        for name, field in (("branch", "assignments__branch_id"), ("department", "department_id")):
            value = uuid_param(self.request, name)
            if value:
                qs = qs.filter(**{field: value}, **(
                    {"assignments__ends_on__isnull": True} if name == "branch" else {}
                ))  # fmt: skip
        return qs.distinct()

    def get_serializer_class(self) -> Any:
        if self.action in ("create", "partial_update"):
            return EmployeeWriteSerializer
        user = self.request.user
        if self.action == "retrieve" and has_permission(user, "employees.manage"):
            return EmployeePersonalSerializer
        return EmployeeSerializer

    def _out(self, employee: Employee, status: int = 200) -> Response:
        employee = self.get_queryset().get(pk=employee.pk) if self.action != "create" else (
            Employee.objects.prefetch_related("assignments__branch").get(pk=employee.pk)
        )  # fmt: skip
        return Response(EmployeePersonalSerializer(employee).data, status=status)

    @extend_schema(request=EmployeeWriteSerializer, responses={201: EmployeePersonalSerializer})
    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = EmployeeWriteSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        v = dict(data.validated_data)
        branch = v.pop("branch", None)
        if branch is None:
            raise serializers.ValidationError({"branch": "Choose the branch they work in."})
        employee = services.create_employee(user=request.user, branch=branch, data=v,
                                            request=request)  # fmt: skip
        return self._out(employee, 201)

    @extend_schema(request=EmployeeWriteSerializer, responses={200: EmployeePersonalSerializer})
    def partial_update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        employee = self.get_object()
        data = EmployeeWriteSerializer(employee, data=request.data, partial=True,
                                       context={"request": request})  # fmt: skip
        data.is_valid(raise_exception=True)
        v = dict(data.validated_data)
        v.pop("branch", None)
        services.update_employee(employee, user=request.user, data=v, request=request)
        return self._out(employee)

    @extend_schema(request=BranchAssignInputSerializer, responses={201: AssignmentSerializer})
    @action(detail=True, methods=["post"])
    def assign(self, request: Request, pk: Any = None) -> Response:
        """Move the employee to a branch (primary) or add a branch they also work in."""
        employee = self.get_object()
        data = BranchAssignInputSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        v = data.validated_data
        row = services.assign_branch(employee, user=request.user, branch=v["branch"],
                                     starts_on=v["starts_on"], primary=v["primary"],
                                     request=request)  # fmt: skip
        return Response(AssignmentSerializer(row).data, status=201)

    @extend_schema(request=EndAssignmentInputSerializer, responses={200: AssignmentSerializer})
    @action(detail=True, methods=["post"], url_path="end-assignment")
    def end_assignment(self, request: Request, pk: Any = None) -> Response:
        employee = self.get_object()
        data = EndAssignmentInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = employee.assignments.filter(pk=data.validated_data["assignment"]).first()
        if row is None:
            raise NotFound("Assignment not found.")
        row = services.end_assignment(
            row, user=request.user, ends_on=data.validated_data["ends_on"], request=request
        )
        return Response(AssignmentSerializer(row).data)

    @extend_schema(request=LeftInputSerializer, responses={200: EmployeePersonalSerializer})
    @action(detail=True, methods=["post"])
    def left(self, request: Request, pk: Any = None) -> Response:
        """Record the employee's last day; their branch assignments end that day."""
        employee = self.get_object()
        data = LeftInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.mark_left(employee, user=request.user, end_date=data.validated_data["end_date"],
                           request=request)  # fmt: skip
        return self._out(employee)

    @extend_schema(responses={200: AssignmentSerializer(many=True)})
    @action(detail=True, methods=["get"])
    def assignments(self, request: Request, pk: Any = None) -> Response:
        employee = self.get_object()
        rows = employee.assignments.select_related("branch")
        return Response(AssignmentSerializer(rows, many=True).data)

    @extend_schema(responses={200: CompensationSerializer(many=True)})
    @action(detail=True, methods=["get"])
    def pay(self, request: Request, pk: Any = None) -> Response:
        """Pay terms, newest first. Only organization-wide ``payroll.view``."""
        employee = self.get_object()
        rows = employee.pay.prefetch_related("lines__component").select_related("created_by")
        return Response(CompensationSerializer(rows, many=True).data)

    @extend_schema(request=CompensationInputSerializer, responses={201: CompensationSerializer})
    @action(detail=True, methods=["post"], url_path="set-pay")
    def set_pay(self, request: Request, pk: Any = None) -> Response:
        employee = self.get_object()
        data = CompensationInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        components = {c.pk: c for c in PayComponent.objects.filter(
            organization_id=employee.organization_id,
            pk__in=[line["component"] for line in v["lines"]],
        )}  # fmt: skip
        if len(components) != len({line["component"] for line in v["lines"]}):
            raise services.HRError("Unknown pay component.", "invalid_component")
        comp = services.set_compensation(
            employee, user=request.user, starts_on=v["starts_on"], base_salary=v["base_salary"],
            commission_rate=v["commission_rate"], note=v["note"], request=request,
            lines=[(components[line["component"]], line["amount"]) for line in v["lines"]],
        )  # fmt: skip
        return Response(CompensationSerializer(comp).data, status=201)


# --- Shifts and attendance ----------------------------------------------------------


def _employee(request: Request, pk: Any) -> Employee:
    row = Employee.objects.filter(organization_id=current_org_id(request), pk=pk).first()
    if row is None:
        raise NotFound("Employee not found.")
    return row


def _branch(request: Request, pk: Any) -> Branch:
    row = Branch.objects.filter(organization_id=current_org_id(request), pk=pk).first()
    if row is None:
        raise NotFound("Branch not found.")
    return row


DAY_FILTERS = [OpenApiParameter("branch", str), OpenApiParameter("employee", str),
               OpenApiParameter("date_from", str), OpenApiParameter("date_to", str)]  # fmt: skip


def _day_filters(request: Request, qs: QuerySet[Any], field: str) -> QuerySet[Any]:
    for name in ("branch", "employee"):
        value = uuid_param(request, name)
        if value:
            qs = qs.filter(**{f"{name}_id": value})
    p = request.query_params
    if p.get("date_from"):
        qs = qs.filter(**{f"{field}__gte": serializers.DateField().to_internal_value(
            p["date_from"])})  # fmt: skip
    if p.get("date_to"):
        qs = qs.filter(**{f"{field}__lte": serializers.DateField().to_internal_value(
            p["date_to"])})  # fmt: skip
    return qs


class ShiftSerializer(serializers.ModelSerializer[Shift]):
    employee_number = serializers.CharField(source="employee.number", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)

    class Meta:
        model = Shift
        fields = ["id", "employee", "employee_number", "employee_name", "branch", "branch_code",
                  "starts_at", "ends_at", "note"]  # fmt: skip
        read_only_fields = ["id"]
        extra_kwargs = {"employee": {"queryset": Employee.objects.all()},
                        "branch": {"queryset": Branch.objects.all()}}  # fmt: skip


@extend_schema_view(list=extend_schema(parameters=DAY_FILTERS))
class ShiftViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.DestroyModelMixin,
    viewsets.GenericViewSet[Shift],
):  # fmt: skip
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "attendance.view", "create": "attendance.manage",
                          "destroy": "attendance.manage"}  # fmt: skip
    serializer_class = ShiftSerializer
    queryset = Shift.objects.none()

    def get_queryset(self) -> QuerySet[Shift]:
        qs = Shift.objects.filter(
            organization_id=current_org_id(self.request),
            branch__in=scoped_branches(self.request.user, "attendance.view"),
        ).select_related("employee", "branch")  # fmt: skip
        return _day_filters(self.request, qs, "starts_at__date")

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = ShiftSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        shift = services.add_shift(
            user=request.user, employee=_employee(request, v["employee"].pk),
            branch=_branch(request, v["branch"].pk), starts_at=v["starts_at"],
            ends_at=v["ends_at"], note=v.get("note", ""), request=request,
        )  # fmt: skip
        return Response(ShiftSerializer(shift).data, status=201)

    def perform_destroy(self, instance: Shift) -> None:
        services.remove_shift(instance, user=self.request.user, request=self.request)


class AttendanceSerializer(serializers.ModelSerializer[Attendance]):
    employee_number = serializers.CharField(source="employee.number", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    recorded_by_name = serializers.SerializerMethodField()
    worked_minutes = serializers.SerializerMethodField()

    class Meta:
        model = Attendance
        fields = ["id", "employee", "employee_number", "employee_name", "branch", "branch_code",
                  "date", "status", "status_label", "check_in", "check_out", "worked_minutes",
                  "note", "recorded_by_name", "updated_at"]  # fmt: skip
        read_only_fields = fields

    def get_recorded_by_name(self, obj: Attendance) -> str | None:
        return _name(obj.recorded_by)

    def get_worked_minutes(self, obj: Attendance) -> int | None:
        if obj.check_in and obj.check_out:
            return int((obj.check_out - obj.check_in).total_seconds() // 60)
        return None


class AttendanceInputSerializer(serializers.Serializer[Any]):
    employee = serializers.UUIDField()
    branch = serializers.UUIDField()
    date = serializers.DateField()
    status = serializers.ChoiceField(choices=AttendanceStatus.choices)
    check_in = serializers.DateTimeField(required=False, allow_null=True)
    check_out = serializers.DateTimeField(required=False, allow_null=True)
    note = serializers.CharField(required=False, allow_blank=True, default="")
    reason = serializers.CharField(required=False, allow_blank=True, default="")


@extend_schema_view(list=extend_schema(parameters=DAY_FILTERS))
class AttendanceViewSet(mixins.ListModelMixin, viewsets.GenericViewSet[Attendance]):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "attendance.view", "create": "attendance.manage"}
    serializer_class = AttendanceSerializer
    queryset = Attendance.objects.none()

    def get_queryset(self) -> QuerySet[Attendance]:
        qs = Attendance.objects.filter(
            organization_id=current_org_id(self.request),
            branch__in=scoped_branches(self.request.user, "attendance.view"),
        ).select_related("employee", "branch", "recorded_by")  # fmt: skip
        return _day_filters(self.request, qs, "date")

    @extend_schema(request=AttendanceInputSerializer, responses={201: AttendanceSerializer})
    def create(self, request: Request) -> Response:
        """Record a day; recording it again corrects it and needs a reason."""
        data = AttendanceInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        existed = Attendance.objects.filter(employee_id=v["employee"], date=v["date"]).exists()
        row = services.record_attendance(
            user=request.user, employee=_employee(request, v["employee"]),
            branch=_branch(request, v["branch"]), date=v["date"], status=v["status"],
            check_in=v.get("check_in"), check_out=v.get("check_out"), note=v["note"],
            reason=v["reason"], request=request,
        )  # fmt: skip
        return Response(AttendanceSerializer(row).data, status=200 if existed else 201)


# --- Leave --------------------------------------------------------------------------


class LeaveTypeSerializer(serializers.ModelSerializer[LeaveType]):
    class Meta:
        model = LeaveType
        fields = ["id", "code", "name", "paid", "is_active"]
        read_only_fields = ["id"]


class LeaveTypeViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, mixins.UpdateModelMixin,
    viewsets.GenericViewSet[LeaveType],
):  # fmt: skip
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "attendance.view", "create": "employees.manage",
                          "partial_update": "employees.manage"}  # fmt: skip
    organization_wide_actions = {"create", "partial_update"}
    serializer_class = LeaveTypeSerializer
    queryset = LeaveType.objects.none()
    http_method_names = ["get", "post", "patch"]

    def get_queryset(self) -> QuerySet[LeaveType]:
        return LeaveType.objects.filter(organization_id=current_org_id(self.request))

    def perform_create(self, serializer: Any) -> None:
        org = current_org_id(self.request)
        if LeaveType.objects.filter(
            organization_id=org, code__iexact=serializer.validated_data["code"]
        ).exists():
            raise services.HRConflict("That code is taken.", "duplicate_code")
        serializer.save(organization_id=org)

    def perform_update(self, serializer: Any) -> None:
        # Whether a type is paid changes past payroll results, so only names change.
        serializer.validated_data.pop("paid", None)
        serializer.validated_data.pop("code", None)
        serializer.save()


class LeaveRequestSerializer(serializers.ModelSerializer[LeaveRequest]):
    employee_number = serializers.CharField(source="employee.number", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True)
    leave_type_name = serializers.CharField(source="leave_type.name", read_only=True)
    paid = serializers.BooleanField(source="leave_type.paid", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    decided_by_name = serializers.SerializerMethodField()
    created_by_name = serializers.SerializerMethodField()

    class Meta:
        model = LeaveRequest
        fields = ["id", "number", "employee", "employee_number", "employee_name", "branch_code",
                  "leave_type", "leave_type_name", "paid", "starts_on", "ends_on", "days",
                  "reason", "status", "status_label", "decision_note", "decided_by_name",
                  "decided_at", "created_by_name", "created_at"]  # fmt: skip
        read_only_fields = fields

    def get_decided_by_name(self, obj: LeaveRequest) -> str | None:
        return _name(obj.decided_by)

    def get_created_by_name(self, obj: LeaveRequest) -> str | None:
        return _name(obj.created_by)


class LeaveInputSerializer(serializers.Serializer[Any]):
    employee = serializers.UUIDField()
    leave_type = serializers.UUIDField()
    starts_on = serializers.DateField()
    ends_on = serializers.DateField()
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class LeaveNoteSerializer(serializers.Serializer[Any]):
    note = serializers.CharField(required=False, allow_blank=True, default="")


@extend_schema_view(list=extend_schema(parameters=[*DAY_FILTERS, OpenApiParameter("status", str)]))
class LeaveRequestViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[LeaveRequest]
):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "attendance.view", "retrieve": "attendance.view",
                          "create": "attendance.manage", "approve": "employees.manage",
                          "reject": "employees.manage", "cancel": "attendance.manage"}  # fmt: skip
    organization_wide_actions = {"approve", "reject"}
    serializer_class = LeaveRequestSerializer
    queryset = LeaveRequest.objects.none()

    def get_queryset(self) -> QuerySet[LeaveRequest]:
        qs = LeaveRequest.objects.filter(
            organization_id=current_org_id(self.request),
            branch__in=scoped_branches(self.request.user, "attendance.view"),
        ).select_related("employee", "branch", "leave_type", "decided_by", "created_by")
        if self.action == "list":
            qs = _day_filters(self.request, qs, "starts_on")
            if self.request.query_params.get("status"):
                qs = qs.filter(status=self.request.query_params["status"])
        return qs

    @extend_schema(request=LeaveInputSerializer, responses={201: LeaveRequestSerializer})
    def create(self, request: Request) -> Response:
        data = LeaveInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        leave_type = LeaveType.objects.filter(organization_id=current_org_id(request),
                                              pk=v["leave_type"]).first()  # fmt: skip
        if leave_type is None:
            raise NotFound("Leave type not found.")
        leave = services.request_leave(
            user=request.user, employee=_employee(request, v["employee"]), leave_type=leave_type,
            starts_on=v["starts_on"], ends_on=v["ends_on"], reason=v["reason"], request=request,
        )  # fmt: skip
        return Response(LeaveRequestSerializer(leave).data, status=201)

    def _decide(self, request: Request, approve: bool) -> Response:
        data = LeaveNoteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        leave = services.decide_leave(
            self.get_object(),
            user=request.user,
            approve=approve,
            note=data.validated_data["note"],
            request=request,
        )
        return Response(LeaveRequestSerializer(leave).data)

    @extend_schema(request=LeaveNoteSerializer, responses={200: LeaveRequestSerializer})
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: Any = None) -> Response:
        return self._decide(request, True)

    @extend_schema(request=LeaveNoteSerializer, responses={200: LeaveRequestSerializer})
    @action(detail=True, methods=["post"])
    def reject(self, request: Request, pk: Any = None) -> Response:
        return self._decide(request, False)

    @extend_schema(request=LeaveNoteSerializer, responses={200: LeaveRequestSerializer})
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: Any = None) -> Response:
        data = LeaveNoteSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        leave = services.cancel_leave(
            self.get_object(), user=request.user, note=data.validated_data["note"], request=request
        )
        return Response(LeaveRequestSerializer(leave).data)


# --- Payroll ------------------------------------------------------------------------


class PayComponentSerializer(serializers.ModelSerializer[PayComponent]):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = PayComponent
        fields = ["id", "code", "name", "kind", "kind_label", "is_active"]
        read_only_fields = ["id", "is_active"]


class PayComponentViewSet(
    mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet[PayComponent]
):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "payroll.view", "create": "payroll.manage",
                          "archive": "payroll.manage"}  # fmt: skip
    organization_wide_actions = {"list", "create", "archive"}
    serializer_class = PayComponentSerializer
    queryset = PayComponent.objects.none()

    def get_queryset(self) -> QuerySet[PayComponent]:
        return PayComponent.objects.filter(organization_id=current_org_id(self.request))

    def perform_create(self, serializer: Any) -> None:
        org = current_org_id(self.request)
        if PayComponent.objects.filter(
            organization_id=org, code__iexact=serializer.validated_data["code"]
        ).exists():
            raise services.HRConflict("That code is taken.", "duplicate_code")
        serializer.save(organization_id=org)

    @extend_schema(request=None, responses={200: PayComponentSerializer})
    @action(detail=True, methods=["post"])
    def archive(self, request: Request, pk: Any = None) -> Response:
        """New pay terms cannot use it; existing terms keep it."""
        row = self.get_object()
        row.is_active = False
        row.save(update_fields=["is_active", "updated_at"])
        return Response(PayComponentSerializer(row).data)


class PayslipSerializer(serializers.ModelSerializer[Payslip]):
    employee_number = serializers.CharField(source="employee.number", read_only=True)
    employee_name = serializers.CharField(source="employee.full_name", read_only=True)

    class Meta:
        model = Payslip
        fields = ["id", "employee", "employee_number", "employee_name", "days_employed",
                  "base_pay", "earnings", "deductions", "unpaid_leave_days", "unpaid_leave",
                  "commission_sales", "commission", "net", "lines"]  # fmt: skip
        read_only_fields = fields


class PayrollRunSerializer(serializers.ModelSerializer[PayrollRun]):
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    prepared_by_name = serializers.SerializerMethodField()
    approved_by_name = serializers.SerializerMethodField()
    statutory = serializers.SerializerMethodField()
    disclaimer = serializers.SerializerMethodField()
    employees = serializers.IntegerField(source="payslips.count", read_only=True)

    class Meta:
        model = PayrollRun
        fields = ["id", "number", "year", "month", "days_basis", "status", "status_label",
                  "total_net", "employees", "skipped", "prepared_by_name", "calculated_at",
                  "approved_by_name", "approved_at", "statutory", "disclaimer"]  # fmt: skip
        read_only_fields = fields

    def get_prepared_by_name(self, obj: PayrollRun) -> str | None:
        return _name(obj.prepared_by)

    def get_approved_by_name(self, obj: PayrollRun) -> str | None:
        return _name(obj.approved_by)

    def get_statutory(self, obj: PayrollRun) -> bool:
        return False

    def get_disclaimer(self, obj: PayrollRun) -> str:
        return services.DISCLAIMER


class PayrollRunDetailSerializer(PayrollRunSerializer):
    payslips = PayslipSerializer(many=True, read_only=True)

    class Meta(PayrollRunSerializer.Meta):
        fields = [*PayrollRunSerializer.Meta.fields, "payslips"]
        read_only_fields = fields


class PayrollRunInputSerializer(serializers.Serializer[Any]):
    year = serializers.IntegerField()
    month = serializers.IntegerField()
    days_basis = serializers.IntegerField(default=30)


class PayrollRunViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[PayrollRun]
):
    """Monthly payroll records. Not statutory payroll and not a WPS file."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "payroll.view", "retrieve": "payroll.view",
                          "create": "payroll.manage", "recalculate": "payroll.manage",
                          "approve": "payroll.approve"}  # fmt: skip
    organization_wide_actions = {"list", "retrieve", "create", "recalculate", "approve"}
    queryset = PayrollRun.objects.none()

    def get_queryset(self) -> QuerySet[PayrollRun]:
        qs = PayrollRun.objects.filter(organization_id=current_org_id(self.request))
        qs = qs.select_related("prepared_by", "approved_by")
        if self.action != "list":
            qs = qs.prefetch_related(Prefetch("payslips", Payslip.objects.select_related(
                "employee")))  # fmt: skip
        return qs

    def get_serializer_class(self) -> Any:
        return PayrollRunSerializer if self.action == "list" else PayrollRunDetailSerializer

    def _out(self, run: PayrollRun, status: int = 200) -> Response:
        return Response(PayrollRunDetailSerializer(self.get_queryset().get(pk=run.pk)).data,
                        status=status)  # fmt: skip

    @extend_schema(request=PayrollRunInputSerializer, responses={201: PayrollRunDetailSerializer})
    def create(self, request: Request) -> Response:
        data = PayrollRunInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        run = services.create_run(user=request.user, year=v["year"], month=v["month"],
                                  days_basis=v["days_basis"], request=request)  # fmt: skip
        return self._out(run, 201)

    @extend_schema(request=None, responses={200: PayrollRunDetailSerializer})
    @action(detail=True, methods=["post"])
    def recalculate(self, request: Request, pk: Any = None) -> Response:
        """Calculate a draft again after pay, leave or sales changed."""
        return self._out(services.recalculate(self.get_object(), user=request.user,
                                              request=request))  # fmt: skip

    @extend_schema(request=None, responses={200: PayrollRunDetailSerializer})
    @action(detail=True, methods=["post"])
    def approve(self, request: Request, pk: Any = None) -> Response:
        """Someone other than the person who last calculated it approves it."""
        return self._out(services.approve_run(self.get_object(), user=request.user,
                                              request=request))  # fmt: skip
