"""Accounting API (Phase 7). Everything here is organization-level: every action
needs its permission organization-wide. Posted journals are never changed through
the API; writes create drafts, post, reverse, or record payment documents."""

from __future__ import annotations

import datetime
from decimal import Decimal
from typing import Any

from django.db import transaction
from django.db.models import Count, Q, QuerySet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import ActionPermission, current_org_id
from apps.access.services import has_permission
from apps.access.viewsets import OrganizationModelViewSet, crud_permissions
from apps.audit.services import record_event
from apps.core.serializers import OrganizationScopedPKField, uuid_param
from apps.customers.models import Customer
from apps.organizations.models import Branch
from apps.suppliers.models import Supplier

from . import outbox, reports, services
from .models import (
    CATEGORY_TYPE,
    Account,
    AccountCategory,
    AccountMapping,
    BankStatementLine,
    CashBankAccount,
    CashBankKind,
    DocumentStatus,
    EventKind,
    EventStatus,
    Expense,
    FiscalYear,
    JournalEntry,
    JournalKind,
    JournalLine,
    JournalStatus,
    MappingKey,
    PartnerPayment,
    PaymentDirection,
    Period,
    PeriodStatus,
    PostingEvent,
)
from .posting import AccountingError, business_today, period_for

VIEW = "accounting.view"
POST = "accounting.post_journal"
LOCK = "accounting.lock_period"
MANAGE = "accounting.manage"
PAY = "accounting.record_payment"


def _date_param(request: Request, name: str, default: datetime.date) -> datetime.date:
    raw = request.query_params.get(name)
    if not raw:
        return default
    try:
        return datetime.date.fromisoformat(raw)
    except ValueError as exc:
        raise serializers.ValidationError({name: "Use the date format YYYY-MM-DD."}) from exc


def _audit(request: Request, verb: str, obj: Any, **metadata: Any) -> None:
    record_event(
        f"accounting.{verb}",
        actor=request.user,
        organization_id=current_org_id(request),
        entity=obj,
        request=request,
        metadata=metadata or None,
    )


class _OrgWide:
    """Every action of these views needs its permission organization-wide."""

    action_permissions: dict[str, str] = {}

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        cls.permission_classes = [IsAuthenticated, ActionPermission]  # type: ignore[attr-defined]
        cls.organization_wide_actions = set(cls.action_permissions)  # type: ignore[attr-defined]

    def initial(self, request: Request, *args: Any, **kwargs: Any) -> None:
        # Plain API views have no ``action``; name it after the method so the
        # organization-wide check applies to them too.
        if getattr(self, "action", None) is None:
            self.action = (request.method or "").lower()
        super().initial(request, *args, **kwargs)  # type: ignore[misc]


def _month_start(day: datetime.date) -> datetime.date:
    return day.replace(day=1)


# --- Chart of accounts and mappings ------------------------------------------------


class LedgerAccountSerializer(serializers.ModelSerializer[Account]):
    category_label = serializers.CharField(source="get_category_display", read_only=True)

    class Meta:
        model = Account
        fields = [
            "id",
            "code",
            "name",
            "name_ar",
            "type",
            "category",
            "category_label",
            "is_control",
            "is_active",
            "description",
        ]
        read_only_fields = ["type"]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        code = attrs.get("code")
        if code is not None:
            attrs["code"] = code = code.strip()
            if not code:
                raise serializers.ValidationError({"code": "Enter a code."})
            org = current_org_id(self.context["request"])
            clash = Account.objects.filter(organization_id=org, code__iexact=code)
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError({"code": "Another account uses this code."})
        category = attrs.get("category")
        if category is not None:
            if self.instance is not None:
                services.check_account_change(
                    self.instance,
                    category=category,
                    is_control=attrs.get("is_control", self.instance.is_control),
                )
            attrs["type"] = CATEGORY_TYPE[category]
        return attrs


class AccountViewSet(_OrgWide, OrganizationModelViewSet):
    queryset = Account.objects.all()
    serializer_class = LedgerAccountSerializer
    action_permissions = crud_permissions(VIEW, MANAGE)
    audit_prefix = "accounting.account"
    pagination_class = None

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        qs = super().filter_list(qs)
        params = self.request.query_params
        if params.get("category"):
            qs = qs.filter(category=params["category"])
        if params.get("type"):
            qs = qs.filter(type=params["type"])
        if params.get("manual") == "true":
            qs = qs.filter(is_control=False, is_active=True)
        return qs.order_by("code")


class MappingSerializer(serializers.ModelSerializer[AccountMapping]):
    account = OrganizationScopedPKField(queryset=Account.objects.all())
    key_label = serializers.CharField(source="get_key_display", read_only=True)
    account_code = serializers.CharField(source="account.code", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)

    class Meta:
        model = AccountMapping
        fields = [
            "id",
            "key",
            "key_label",
            "account",
            "account_code",
            "account_name",
            "effective_from",
            "created_at",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        account: Account = attrs["account"]
        if not account.is_active:
            raise serializers.ValidationError({"account": "Choose an active account."})
        org = current_org_id(self.context["request"])
        if AccountMapping.objects.filter(
            organization_id=org, key=attrs["key"], effective_from=attrs["effective_from"]
        ).exists():
            raise serializers.ValidationError(
                {"effective_from": "This rule already has a mapping from that date."}
            )
        return attrs


class MappingViewSet(
    _OrgWide, mixins.ListModelMixin, mixins.CreateModelMixin, viewsets.GenericViewSet[Any]
):
    """Mappings are added, never edited, so journals keep explaining themselves."""

    serializer_class = MappingSerializer
    queryset = AccountMapping.objects.none()  # for the schema; get_queryset scopes it
    action_permissions = {"list": VIEW, "create": MANAGE, "current": VIEW}
    pagination_class = None

    def get_queryset(self) -> QuerySet[AccountMapping]:
        return AccountMapping.objects.filter(
            organization_id=current_org_id(self.request)
        ).select_related("account")

    def perform_create(self, serializer: Any) -> None:
        with transaction.atomic():
            mapping = serializer.save(
                organization_id=current_org_id(self.request), created_by=self.request.user
            )
            _audit(
                self.request,
                "mapping.created",
                mapping,
                key=mapping.key,
                account=mapping.account.code,
                effective_from=mapping.effective_from.isoformat(),
            )

    @extend_schema(
        parameters=[OpenApiParameter("date", OpenApiTypes.DATE)],
        responses={200: OpenApiTypes.OBJECT},
    )
    @action(detail=False, methods=["get"])
    def current(self, request: Request) -> Response:
        """The account each rule uses on a date (default today)."""
        day = _date_param(request, "date", business_today())
        rows = []
        for key, label in MappingKey.choices:
            mapping = (
                self.get_queryset()
                .filter(key=key, effective_from__lte=day)
                .order_by("-effective_from")
                .first()
            )
            rows.append({
                "key": key,
                "label": label,
                "account_id": str(mapping.account_id) if mapping else None,
                "account_code": mapping.account.code if mapping else "",
                "account_name": mapping.account.name if mapping else "",
                "effective_from": mapping.effective_from.isoformat() if mapping else None,
            })  # fmt: skip
        return Response({"date": day.isoformat(), "mappings": rows})


# --- Fiscal years and periods ------------------------------------------------------


class PeriodSerializer(serializers.ModelSerializer[Period]):
    fiscal_year_name = serializers.CharField(source="fiscal_year.name", read_only=True)

    class Meta:
        model = Period
        fields = [
            "id",
            "fiscal_year",
            "fiscal_year_name",
            "number",
            "name",
            "start_date",
            "end_date",
            "status",
            "closed_at",
            "locked_at",
        ]
        read_only_fields = fields


class FiscalYearSerializer(serializers.ModelSerializer[FiscalYear]):
    periods = PeriodSerializer(many=True, read_only=True)

    class Meta:
        model = FiscalYear
        fields = ["id", "name", "start_date", "end_date", "periods"]
        read_only_fields = ["end_date"]
        extra_kwargs = {"name": {"required": False, "allow_blank": True}}


class FiscalYearViewSet(
    _OrgWide,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[Any],
):
    serializer_class = FiscalYearSerializer
    queryset = FiscalYear.objects.none()  # for the schema; get_queryset scopes it
    action_permissions = {"list": VIEW, "retrieve": VIEW, "create": MANAGE}
    pagination_class = None

    def get_queryset(self) -> QuerySet[FiscalYear]:
        return FiscalYear.objects.filter(
            organization_id=current_org_id(self.request)
        ).prefetch_related("periods__fiscal_year")

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        year = services.create_fiscal_year(
            current_org_id(request),
            start_date=serializer.validated_data["start_date"],
            name=serializer.validated_data.get("name", ""),
            user=request.user,
        )
        _audit(request, "fiscal_year.created", year, name=year.name)
        return Response(self.get_serializer(self.get_queryset().get(pk=year.pk)).data, status=201)


class PeriodDetailSerializer(PeriodSerializer):
    unposted_events = serializers.SerializerMethodField()
    draft_journals = serializers.SerializerMethodField()
    journal_count = serializers.IntegerField(read_only=True)

    class Meta(PeriodSerializer.Meta):
        fields = [*PeriodSerializer.Meta.fields, "unposted_events", "draft_journals",
                  "journal_count"]  # fmt: skip
        read_only_fields = fields

    def _unposted(self, obj: Period) -> dict[str, int]:
        cache = self.context.setdefault("_unposted", {})
        if obj.pk not in cache:
            cache[obj.pk] = services.unposted_in(obj)
        return cache[obj.pk]

    def get_unposted_events(self, obj: Period) -> int:
        return self._unposted(obj)["events"]

    def get_draft_journals(self, obj: Period) -> int:
        return self._unposted(obj)["drafts"]


class PeriodViewSet(
    _OrgWide, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[Any]
):
    serializer_class = PeriodDetailSerializer
    queryset = Period.objects.none()  # for the schema; get_queryset scopes it
    action_permissions = {
        "list": VIEW,
        "retrieve": VIEW,
        "close": LOCK,
        "reopen": LOCK,
        "lock": LOCK,
    }
    pagination_class = None

    def get_queryset(self) -> QuerySet[Period]:
        qs = (
            Period.objects.filter(organization_id=current_org_id(self.request))
            .select_related("fiscal_year")
            .annotate(journal_count=Count("journals", filter=Q(journals__status="posted")))
        )
        year = uuid_param(self.request, "fiscal_year")
        if year:
            qs = qs.filter(fiscal_year_id=year)
        return qs.order_by("start_date")

    def _change(self, request: Request, fn: Any, verb: str) -> Response:
        period = self.get_object()
        period = fn(period, user=request.user)
        _audit(request, f"period.{verb}", period, name=period.name)
        return Response(self.get_serializer(self.get_queryset().get(pk=period.pk)).data)

    @extend_schema(request=None, responses=PeriodDetailSerializer)
    @action(detail=True, methods=["post"])
    def close(self, request: Request, pk: Any = None) -> Response:
        return self._change(request, services.close_period, "closed")

    @extend_schema(request=None, responses=PeriodDetailSerializer)
    @action(detail=True, methods=["post"])
    def reopen(self, request: Request, pk: Any = None) -> Response:
        return self._change(request, services.reopen_period, "reopened")

    @extend_schema(request=None, responses=PeriodDetailSerializer)
    @action(detail=True, methods=["post"])
    def lock(self, request: Request, pk: Any = None) -> Response:
        return self._change(request, services.lock_period, "locked")


# --- Journals ----------------------------------------------------------------------


class JournalLineSerializer(serializers.ModelSerializer[JournalLine]):
    account_code = serializers.CharField(source="account.code", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)
    branch_code = serializers.CharField(source="branch.code", read_only=True, default="")

    class Meta:
        model = JournalLine
        fields = [
            "id",
            "line_no",
            "account",
            "account_code",
            "account_name",
            "debit",
            "credit",
            "description",
            "branch",
            "branch_code",
            "customer",
            "supplier",
            "reference",
            "party_name",
            "due_date",
        ]
        read_only_fields = fields


class JournalSerializer(serializers.ModelSerializer[JournalEntry]):
    period_name = serializers.CharField(source="period.name", read_only=True)
    created_by_name = serializers.SerializerMethodField()
    posted_by_name = serializers.SerializerMethodField()
    reversed_by = serializers.SerializerMethodField()
    reversed_by_number = serializers.SerializerMethodField()
    reversal_of_number = serializers.CharField(
        source="reversal_of.number", read_only=True, default=""
    )

    class Meta:
        model = JournalEntry
        fields = [
            "id",
            "number",
            "date",
            "period",
            "period_name",
            "kind",
            "status",
            "source_type",
            "source_id",
            "source_number",
            "memo",
            "currency",
            "total",
            "reversal_of",
            "reversal_of_number",
            "reversed_by",
            "reversed_by_number",
            "created_by_name",
            "posted_by_name",
            "posted_at",
            "created_at",
        ]
        read_only_fields = fields

    def get_created_by_name(self, obj: JournalEntry) -> str:
        return _name(obj.created_by)

    def get_posted_by_name(self, obj: JournalEntry) -> str:
        return _name(obj.posted_by)

    def _reversal(self, obj: JournalEntry) -> JournalEntry | None:
        try:
            return obj.reversed_by
        except JournalEntry.DoesNotExist:
            return None

    def get_reversed_by(self, obj: JournalEntry) -> str | None:
        rev = self._reversal(obj)
        return str(rev.pk) if rev else None

    def get_reversed_by_number(self, obj: JournalEntry) -> str:
        rev = self._reversal(obj)
        return rev.number if rev else ""


def _name(user: Any) -> str:
    if user is None:
        return ""
    return str(getattr(user, "full_name", "") or getattr(user, "email", "") or user)


class JournalDetailSerializer(JournalSerializer):
    lines = JournalLineSerializer(many=True, read_only=True)
    debit_total = serializers.SerializerMethodField()
    credit_total = serializers.SerializerMethodField()

    class Meta(JournalSerializer.Meta):
        fields = [*JournalSerializer.Meta.fields, "lines", "debit_total", "credit_total"]
        read_only_fields = fields

    def get_debit_total(self, obj: JournalEntry) -> str:
        return reports.s(sum((ln.debit for ln in obj.lines.all()), reports.ZERO))

    def get_credit_total(self, obj: JournalEntry) -> str:
        return reports.s(sum((ln.credit for ln in obj.lines.all()), reports.ZERO))


class ManualLineInputSerializer(serializers.Serializer[Any]):
    account = OrganizationScopedPKField(queryset=Account.objects.all())
    debit = serializers.DecimalField(
        max_digits=20, decimal_places=4, required=False, default=Decimal(0)
    )
    credit = serializers.DecimalField(
        max_digits=20, decimal_places=4, required=False, default=Decimal(0)
    )
    description = serializers.CharField(max_length=300, required=False, allow_blank=True)
    branch = OrganizationScopedPKField(
        queryset=Branch.objects.all(), required=False, allow_null=True
    )


class ManualJournalInputSerializer(serializers.Serializer[Any]):
    date = serializers.DateField()
    memo = serializers.CharField(max_length=300)
    lines = ManualLineInputSerializer(many=True)


class ReverseInputSerializer(serializers.Serializer[Any]):
    reason = serializers.CharField(max_length=200)
    date = serializers.DateField(required=False, allow_null=True)


class PostInputSerializer(serializers.Serializer[Any]):
    into_closed_period = serializers.BooleanField(required=False, default=False)


class JournalViewSet(
    _OrgWide,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet[Any],
):
    queryset = JournalEntry.objects.none()  # for the schema; get_queryset scopes it
    action_permissions = {
        "list": VIEW,
        "retrieve": VIEW,
        "create": POST,
        "update": POST,
        "destroy": POST,
        "post": POST,
        "reverse": POST,
    }

    def get_serializer_class(self) -> Any:
        return JournalSerializer if self.action == "list" else JournalDetailSerializer

    def get_queryset(self) -> QuerySet[JournalEntry]:
        qs = JournalEntry.objects.filter(organization_id=current_org_id(self.request))
        qs = qs.select_related("period", "created_by", "posted_by", "reversal_of", "reversed_by")
        if self.action != "list":
            return qs.prefetch_related("lines__account", "lines__branch")
        params = self.request.query_params
        for name in ("status", "kind", "source_type"):
            if params.get(name):
                qs = qs.filter(**{name: params[name]})
        if params.get("date_from"):
            qs = qs.filter(date__gte=_date_param(self.request, "date_from", datetime.date.min))
        if params.get("date_to"):
            qs = qs.filter(date__lte=_date_param(self.request, "date_to", datetime.date.max))
        account = uuid_param(self.request, "account")
        if account:
            qs = qs.filter(lines__account_id=account).distinct()
        if params.get("q"):
            q = params["q"].strip()
            qs = qs.filter(
                Q(number__icontains=q) | Q(memo__icontains=q) | Q(source_number__icontains=q)
            )
        return qs.order_by("-date", "-created_at")

    def _input(self, request: Request) -> dict[str, Any]:
        data = ManualJournalInputSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        values = data.validated_data
        values["lines"] = [
            services.ManualLine(
                account=ln["account"],
                debit=ln.get("debit") or Decimal(0),
                credit=ln.get("credit") or Decimal(0),
                description=ln.get("description", ""),
                branch=ln.get("branch"),
            )
            for ln in values["lines"]
        ]
        return values

    def _detail(self, entry: JournalEntry) -> Response:
        return Response(JournalDetailSerializer(self.get_queryset().get(pk=entry.pk)).data)

    @extend_schema(request=ManualJournalInputSerializer, responses={201: JournalDetailSerializer})
    def create(self, request: Request) -> Response:
        values = self._input(request)
        entry = services.save_draft(current_org_id(request), user=request.user, **values)
        _audit(request, "journal.drafted", entry, memo=entry.memo)
        return Response(
            JournalDetailSerializer(self.get_queryset().get(pk=entry.pk)).data, status=201
        )

    @extend_schema(request=ManualJournalInputSerializer, responses=JournalDetailSerializer)
    def update(self, request: Request, pk: Any = None) -> Response:
        entry = self.get_object()
        values = self._input(request)
        entry = services.save_draft(
            current_org_id(request), user=request.user, entry=entry, **values
        )
        return self._detail(entry)

    def perform_destroy(self, instance: JournalEntry) -> None:
        if instance.status != JournalStatus.DRAFT:
            raise AccountingError("Posted journals cannot be deleted.", "posted")
        services.delete_draft(instance)
        record_event(
            "accounting.journal.draft_deleted",
            actor=self.request.user,
            organization_id=instance.organization_id,
            entity_type="accounting.journalentry",
            entity_id=str(instance.pk),
            request=self.request,
        )

    @extend_schema(request=PostInputSerializer, responses=JournalDetailSerializer)
    @action(detail=True, methods=["post"])
    def post(self, request: Request, pk: Any = None) -> Response:
        from .posting import post_draft

        entry = self.get_object()
        data = PostInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        entry = post_draft(
            entry, user=request.user, allow_closed=data.validated_data["into_closed_period"]
        )
        _audit(request, "journal.posted", entry, number=entry.number, total=str(entry.total))
        return self._detail(entry)

    @extend_schema(request=ReverseInputSerializer, responses={201: JournalDetailSerializer})
    @action(detail=True, methods=["post"])
    def reverse(self, request: Request, pk: Any = None) -> Response:
        entry = self.get_object()
        data = ReverseInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        reversal = services.reverse_manual(
            entry,
            user=request.user,
            date=data.validated_data.get("date"),
            reason=data.validated_data["reason"],
        )
        _audit(request, "journal.reversed", entry, number=entry.number, reversal=reversal.number)
        return Response(
            JournalDetailSerializer(self.get_queryset().get(pk=reversal.pk)).data, status=201
        )


# --- Posting events ----------------------------------------------------------------


class PostingEventSerializer(serializers.ModelSerializer[PostingEvent]):
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)
    journal_number = serializers.CharField(source="journal.number", read_only=True, default="")
    date = serializers.SerializerMethodField()

    class Meta:
        model = PostingEvent
        fields = [
            "id",
            "kind",
            "kind_label",
            "source_id",
            "source_number",
            "occurred_at",
            "date",
            "status",
            "attempts",
            "error_code",
            "error",
            "post_on",
            "journal",
            "journal_number",
            "processed_at",
        ]
        read_only_fields = fields

    def get_date(self, obj: PostingEvent) -> str:
        return (obj.post_on or outbox.event_date(obj)).isoformat()


class RetryInputSerializer(serializers.Serializer[Any]):
    post_on = serializers.DateField(required=False, allow_null=True)
    into_closed_period = serializers.BooleanField(required=False, default=False)


class PostingEventViewSet(
    _OrgWide, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[Any]
):
    serializer_class = PostingEventSerializer
    queryset = PostingEvent.objects.none()  # for the schema; get_queryset scopes it
    action_permissions = {"list": VIEW, "retrieve": VIEW, "retry": POST, "post_pending": POST}

    def get_queryset(self) -> QuerySet[PostingEvent]:
        qs = PostingEvent.objects.filter(
            organization_id=current_org_id(self.request)
        ).select_related("journal")
        params = self.request.query_params
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        if params.get("kind"):
            qs = qs.filter(kind=params["kind"])
        return qs.order_by("-id")

    @extend_schema(request=RetryInputSerializer, responses=PostingEventSerializer)
    @action(detail=True, methods=["post"])
    def retry(self, request: Request, pk: Any = None) -> Response:
        """Post a failed event again. Moving it to another date (into an open period)
        or into a closed period needs ``accounting.lock_period``."""
        event = self.get_object()
        data = RetryInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        post_on = data.validated_data.get("post_on")
        into_closed = data.validated_data["into_closed_period"]
        if (post_on or into_closed) and not has_permission(request.user, LOCK):
            raise AccountingError(
                "Only someone who may close periods can move a posting to another date "
                "or into a closed period.",
                "not_allowed",
            )
        event = outbox.retry(event, user=request.user, post_on=post_on, allow_closed=into_closed)
        record_event(
            "accounting.event.retried",
            actor=request.user,
            organization_id=event.organization_id,
            entity_type="accounting.postingevent",
            entity_id=str(event.pk),
            request=request,
            metadata={
                "kind": event.kind,
                "status": event.status,
                "post_on": post_on.isoformat() if post_on else None,
                "into_closed_period": into_closed,
            },
        )
        return Response(PostingEventSerializer(event).data)

    @extend_schema(request=None, responses={200: OpenApiTypes.OBJECT})
    @action(detail=False, methods=["post"], url_path="post-pending")
    def post_pending(self, request: Request) -> Response:
        """Post waiting events now instead of waiting for the background worker."""
        return Response(outbox.process_pending(organization_id=current_org_id(request)))


# --- Cash and bank accounts, expenses, payments ------------------------------------


class CashBankSerializer(serializers.ModelSerializer[CashBankAccount]):
    account = OrganizationScopedPKField(queryset=Account.objects.all())
    branch = OrganizationScopedPKField(
        queryset=Branch.objects.all(), required=False, allow_null=True
    )
    account_code = serializers.CharField(source="account.code", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)

    class Meta:
        model = CashBankAccount
        fields = [
            "id",
            "name",
            "kind",
            "account",
            "account_code",
            "account_name",
            "branch",
            "bank_name",
            "account_reference",
            "is_active",
        ]

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        account = attrs.get("account")
        if account is not None and account.category != AccountCategory.CASH_BANK:
            raise serializers.ValidationError(
                {"account": "Choose an account in the cash and bank category."}
            )
        name = attrs.get("name")
        if name:
            org = current_org_id(self.context["request"])
            clash = CashBankAccount.objects.filter(organization_id=org, name__iexact=name)
            if self.instance is not None:
                clash = clash.exclude(pk=self.instance.pk)
            if clash.exists():
                raise serializers.ValidationError({"name": "Another account uses this name."})
        return attrs


class CashBankViewSet(_OrgWide, OrganizationModelViewSet):
    queryset = CashBankAccount.objects.all()
    serializer_class = CashBankSerializer
    action_permissions = crud_permissions(VIEW, MANAGE)
    audit_prefix = "accounting.cash_bank"
    pagination_class = None

    def select_related_fields(self) -> list[str]:
        return ["account"]


class ExpenseSerializer(serializers.ModelSerializer[Expense]):
    account = OrganizationScopedPKField(queryset=Account.objects.all())
    paid_from = OrganizationScopedPKField(queryset=CashBankAccount.objects.all())
    branch = OrganizationScopedPKField(
        queryset=Branch.objects.all(), required=False, allow_null=True
    )
    supplier = OrganizationScopedPKField(
        queryset=Supplier.objects.all(), required=False, allow_null=True
    )
    account_code = serializers.CharField(source="account.code", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)
    paid_from_name = serializers.CharField(source="paid_from.name", read_only=True)
    journal_number = serializers.CharField(source="journal.number", read_only=True, default="")
    void_journal_number = serializers.CharField(
        source="void_journal.number", read_only=True, default=""
    )

    class Meta:
        model = Expense
        fields = [
            "id",
            "number",
            "date",
            "branch",
            "account",
            "account_code",
            "account_name",
            "paid_from",
            "paid_from_name",
            "supplier",
            "amount",
            "description",
            "reference",
            "status",
            "journal",
            "journal_number",
            "void_journal",
            "void_journal_number",
            "void_reason",
            "created_at",
        ]
        read_only_fields = [
            "number",
            "status",
            "journal",
            "void_journal",
            "void_reason",
            "created_at",
        ]


class ReasonInputSerializer(serializers.Serializer[Any]):
    reason = serializers.CharField(max_length=200)


class ExpenseViewSet(
    _OrgWide,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[Any],
):
    serializer_class = ExpenseSerializer
    queryset = Expense.objects.none()  # for the schema; get_queryset scopes it
    action_permissions = {"list": VIEW, "retrieve": VIEW, "create": PAY, "void": PAY}

    def get_queryset(self) -> QuerySet[Expense]:
        qs = Expense.objects.filter(organization_id=current_org_id(self.request)).select_related(
            "account", "paid_from", "journal", "void_journal"
        )
        status_ = self.request.query_params.get("status")
        if status_:
            qs = qs.filter(status=status_)
        return qs

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        expense = services.create_expense(
            current_org_id(request),
            date=v["date"],
            account=v["account"],
            paid_from=v["paid_from"],
            amount=v["amount"],
            description=v["description"],
            reference=v.get("reference", ""),
            branch=v.get("branch"),
            supplier=v.get("supplier"),
            user=request.user,
        )
        _audit(request, "expense.created", expense, number=expense.number,
               amount=str(expense.amount))  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=expense.pk)).data,
                        status=201)  # fmt: skip

    @extend_schema(request=ReasonInputSerializer, responses=ExpenseSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request: Request, pk: Any = None) -> Response:
        data = ReasonInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        expense = services.void_expense(
            self.get_object(), user=request.user, reason=data.validated_data["reason"]
        )
        _audit(request, "expense.voided", expense, number=expense.number,
               reason=expense.void_reason)  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=expense.pk)).data)


class AllocationSerializer(serializers.Serializer[Any]):
    reference = serializers.CharField(max_length=60)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)


class PartnerPaymentSerializer(serializers.ModelSerializer[PartnerPayment]):
    supplier = OrganizationScopedPKField(
        queryset=Supplier.objects.all(), required=False, allow_null=True
    )
    customer = OrganizationScopedPKField(
        queryset=Customer.objects.all(), required=False, allow_null=True
    )
    cash_bank = OrganizationScopedPKField(queryset=CashBankAccount.objects.all())
    allocations = AllocationSerializer(many=True, required=False)
    party_name = serializers.SerializerMethodField()
    cash_bank_name = serializers.CharField(source="cash_bank.name", read_only=True)
    journal_number = serializers.CharField(source="journal.number", read_only=True, default="")
    void_journal_number = serializers.CharField(
        source="void_journal.number", read_only=True, default=""
    )

    class Meta:
        model = PartnerPayment
        fields = [
            "id",
            "number",
            "direction",
            "supplier",
            "customer",
            "party_name",
            "date",
            "cash_bank",
            "cash_bank_name",
            "amount",
            "unallocated",
            "allocations",
            "reference",
            "note",
            "status",
            "journal",
            "journal_number",
            "void_journal",
            "void_journal_number",
            "void_reason",
            "created_at",
        ]
        read_only_fields = [
            "number",
            "unallocated",
            "status",
            "journal",
            "void_journal",
            "void_reason",
            "created_at",
        ]

    def get_party_name(self, obj: PartnerPayment) -> str:
        party = obj.supplier or obj.customer
        return party.name if party else ""

    def to_representation(self, instance: PartnerPayment) -> dict[str, Any]:
        data = super().to_representation(instance)
        data["allocations"] = [
            {"reference": a.reference, "amount": str(a.amount)} for a in instance.allocations.all()
        ]
        return data


class PartnerPaymentViewSet(
    _OrgWide,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet[Any],
):
    serializer_class = PartnerPaymentSerializer
    queryset = PartnerPayment.objects.none()  # for the schema; get_queryset scopes it
    action_permissions = {"list": VIEW, "retrieve": VIEW, "create": PAY, "void": PAY}

    def get_queryset(self) -> QuerySet[PartnerPayment]:
        qs = (
            PartnerPayment.objects.filter(organization_id=current_org_id(self.request))
            .select_related("supplier", "customer", "cash_bank", "journal", "void_journal")
            .prefetch_related("allocations")
        )
        params = self.request.query_params
        if params.get("direction"):
            qs = qs.filter(direction=params["direction"])
        if params.get("status"):
            qs = qs.filter(status=params["status"])
        return qs

    def create(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        data = self.get_serializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        payment = services.create_partner_payment(
            current_org_id(request),
            direction=v["direction"],
            date=v["date"],
            cash_bank=v["cash_bank"],
            amount=v["amount"],
            supplier=v.get("supplier"),
            customer=v.get("customer"),
            allocations=[
                services.AllocationInput(a["reference"], a["amount"])
                for a in v.get("allocations", [])
            ],
            reference=v.get("reference", ""),
            note=v.get("note", ""),
            user=request.user,
        )
        _audit(request, "payment.created", payment, number=payment.number,
               amount=str(payment.amount), direction=payment.direction)  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=payment.pk)).data,
                        status=201)  # fmt: skip

    @extend_schema(request=ReasonInputSerializer, responses=PartnerPaymentSerializer)
    @action(detail=True, methods=["post"])
    def void(self, request: Request, pk: Any = None) -> Response:
        data = ReasonInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        payment = services.void_partner_payment(
            self.get_object(), user=request.user, reason=data.validated_data["reason"]
        )
        _audit(request, "payment.voided", payment, number=payment.number,
               reason=payment.void_reason)  # fmt: skip
        return Response(self.get_serializer(self.get_queryset().get(pk=payment.pk)).data)


# --- Bank reconciliation -----------------------------------------------------------


class StatementLineSerializer(serializers.ModelSerializer[BankStatementLine]):
    matched_journal = serializers.SerializerMethodField()

    class Meta:
        model = BankStatementLine
        fields = [
            "id",
            "cash_bank",
            "date",
            "description",
            "reference",
            "amount",
            "matched_line",
            "matched_journal",
            "matched_at",
        ]
        read_only_fields = fields

    def get_matched_journal(self, obj: BankStatementLine) -> str:
        return obj.matched_line.entry.number if obj.matched_line else ""


class StatementLineInputSerializer(serializers.Serializer[Any]):
    date = serializers.DateField()
    description = serializers.CharField(max_length=200)
    reference = serializers.CharField(max_length=60, required=False, allow_blank=True)
    amount = serializers.DecimalField(max_digits=14, decimal_places=2)


class StatementImportSerializer(serializers.Serializer[Any]):
    cash_bank = OrganizationScopedPKField(queryset=CashBankAccount.objects.all())
    lines = StatementLineInputSerializer(many=True)


class MatchInputSerializer(serializers.Serializer[Any]):
    journal_line = serializers.IntegerField()


class StatementLineViewSet(_OrgWide, mixins.ListModelMixin, viewsets.GenericViewSet[Any]):
    serializer_class = StatementLineSerializer
    queryset = BankStatementLine.objects.none()  # for the schema; get_queryset scopes it
    action_permissions = {"list": VIEW, "create": PAY, "match": PAY, "unmatch": PAY}
    pagination_class = None

    def get_queryset(self) -> QuerySet[BankStatementLine]:
        qs = BankStatementLine.objects.filter(
            organization_id=current_org_id(self.request)
        ).select_related("matched_line__entry", "cash_bank")
        cash_bank = uuid_param(self.request, "cash_bank")
        if cash_bank:
            qs = qs.filter(cash_bank_id=cash_bank)
        matched = self.request.query_params.get("matched")
        if matched in ("true", "false"):
            qs = qs.filter(matched_line__isnull=matched == "false")
        return qs.order_by("date", "created_at")

    @extend_schema(
        request=StatementImportSerializer, responses={201: StatementLineSerializer(many=True)}
    )
    def create(self, request: Request) -> Response:
        data = StatementImportSerializer(data=request.data, context={"request": request})
        data.is_valid(raise_exception=True)
        cash_bank = data.validated_data["cash_bank"]
        rows = services.add_statement_lines(
            cash_bank,
            lines=[
                services.StatementLineInput(
                    date=ln["date"],
                    description=ln["description"],
                    amount=ln["amount"],
                    reference=ln.get("reference", ""),
                )
                for ln in data.validated_data["lines"]
            ],
            user=request.user,
        )
        _audit(request, "statement.imported", cash_bank, lines=len(rows))
        return Response(StatementLineSerializer(rows, many=True).data, status=201)

    def _line(self, pk: Any) -> BankStatementLine:
        line = self.get_queryset().filter(pk=pk).first()
        if line is None:
            raise NotFound()
        return line

    @extend_schema(request=MatchInputSerializer, responses=StatementLineSerializer)
    @action(detail=True, methods=["post"])
    def match(self, request: Request, pk: Any = None) -> Response:
        line = self._line(pk)
        data = MatchInputSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        journal_line = (
            JournalLine.objects.filter(
                pk=data.validated_data["journal_line"],
                entry__organization_id=current_org_id(request),
            )
            .select_related("entry")
            .first()
        )
        if journal_line is None:
            raise AccountingError("That ledger line does not exist.", "invalid_match")
        line = services.match_statement_line(line, journal_line, user=request.user)
        _audit(request, "statement.matched", line, journal=journal_line.entry.number)
        return Response(StatementLineSerializer(self._line(line.pk)).data)

    @extend_schema(request=None, responses=StatementLineSerializer)
    @action(detail=True, methods=["post"])
    def unmatch(self, request: Request, pk: Any = None) -> Response:
        line = services.unmatch_statement_line(self._line(pk), user=request.user)
        _audit(request, "statement.unmatched", line)
        return Response(StatementLineSerializer(self._line(line.pk)).data)


class BankReconciliationView(_OrgWide, APIView):
    """Book balance against statement balance for one cash or bank account, with the
    items on each side that are not matched yet."""

    action_permissions = {"get": VIEW}

    @extend_schema(
        parameters=[
            OpenApiParameter("cash_bank", OpenApiTypes.UUID, required=True),
            OpenApiParameter("as_of", OpenApiTypes.DATE),
        ],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request) -> Response:
        org = current_org_id(request)
        cash_bank_id = uuid_param(request, "cash_bank")
        cash_bank = (
            CashBankAccount.objects.filter(organization_id=org, pk=cash_bank_id).first()
            if cash_bank_id
            else None
        )
        if cash_bank is None:
            raise NotFound()
        as_of = _date_param(request, "as_of", business_today())
        lines = reports.posted_lines(org).filter(
            account_id=cash_bank.account_id, entry__date__lte=as_of
        )
        book = sum((ln.debit - ln.credit for ln in lines.only("debit", "credit")), reports.ZERO)
        statement = BankStatementLine.objects.filter(cash_bank=cash_bank, date__lte=as_of)
        statement_balance = sum((ln.amount for ln in statement), reports.ZERO)
        unmatched_book = (
            lines.filter(statement_line__isnull=True)
            .select_related("entry")
            .order_by("entry__date", "id")
        )
        unmatched_statement = statement.filter(matched_line__isnull=True)
        book_open = sum((ln.debit - ln.credit for ln in unmatched_book), reports.ZERO)
        statement_open = sum((ln.amount for ln in unmatched_statement), reports.ZERO)
        return Response({
            "cash_bank": str(cash_bank.pk),
            "name": cash_bank.name,
            "as_of": as_of.isoformat(),
            "book_balance": reports.s(book),
            "statement_balance": reports.s(statement_balance),
            "difference": reports.s(book - statement_balance),
            "unmatched_book_total": reports.s(book_open),
            "unmatched_statement_total": reports.s(statement_open),
            # Matched items agree, so book - statement = unmatched book - unmatched statement.
            "explained": reports.q_ledger(book - statement_balance)
            == reports.q_ledger(book_open - statement_open),
            "unmatched_book": [
                {
                    "id": ln.pk,
                    "date": ln.entry.date.isoformat(),
                    "number": ln.entry.number,
                    "memo": ln.entry.memo,
                    "reference": ln.reference,
                    "amount": reports.s(ln.debit - ln.credit),
                }
                for ln in unmatched_book[:500]
            ],
            "unmatched_statement": StatementLineSerializer(unmatched_statement, many=True).data,
        })  # fmt: skip


# --- Overview and reports ----------------------------------------------------------


class OverviewView(_OrgWide, APIView):
    action_permissions = {"get": VIEW}

    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        org = current_org_id(request)
        today = business_today()
        events = {
            row["status"]: row["n"]
            for row in PostingEvent.objects.filter(organization_id=org)
            .values("status")
            .annotate(n=Count("id"))
        }
        try:
            period = period_for(org, today)
            current = PeriodSerializer(period).data
        except AccountingError:
            current = None
        open_before = Period.objects.filter(
            organization_id=org, end_date__lt=_month_start(today), status=PeriodStatus.OPEN
        ).count()
        month = reports.profit_and_loss(org, date_from=_month_start(today), date_to=today)
        return Response({
            "today": today.isoformat(),
            "current_period": current,
            "earlier_periods_open": open_before,
            "events": {s: events.get(s, 0) for s in EventStatus.values},
            "draft_journals": JournalEntry.objects.filter(
                organization_id=org, status=JournalStatus.DRAFT
            ).count(),
            "has_chart": Account.objects.filter(organization_id=org).exists(),
            "month": {
                "revenue": month["revenue"],
                "gross_profit": month["gross_profit"],
                "net_profit": month["net_profit"],
            },
        })  # fmt: skip


class _Report(_OrgWide, APIView):
    action_permissions = {"get": VIEW}

    def range(self, request: Request) -> tuple[datetime.date, datetime.date]:
        today = business_today()
        date_from = _date_param(request, "date_from", _month_start(today))
        date_to = _date_param(request, "date_to", today)
        if date_to < date_from:
            raise serializers.ValidationError({"date_to": "Must be on or after the start date."})
        return date_from, date_to


RANGE = [OpenApiParameter("date_from", OpenApiTypes.DATE),
         OpenApiParameter("date_to", OpenApiTypes.DATE)]  # fmt: skip


class TrialBalanceView(_Report):
    @extend_schema(parameters=RANGE, responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        a, b = self.range(request)
        return Response(reports.trial_balance(current_org_id(request), date_from=a, date_to=b))


class GeneralLedgerView(_Report):
    @extend_schema(
        parameters=[*RANGE, OpenApiParameter("account", OpenApiTypes.UUID, required=True),
                    OpenApiParameter("branch", OpenApiTypes.UUID)],
        responses={200: OpenApiTypes.OBJECT},
    )  # fmt: skip
    def get(self, request: Request) -> Response:
        org = current_org_id(request)
        account_id = uuid_param(request, "account")
        account = (
            Account.objects.filter(organization_id=org, pk=account_id).first()
            if account_id
            else None
        )
        if account is None:
            raise serializers.ValidationError({"account": "Choose an account."})
        a, b = self.range(request)
        return Response(
            reports.general_ledger(
                org,
                account=account,
                date_from=a,
                date_to=b,
                branch_id=uuid_param(request, "branch"),
            )  # fmt: skip
        )


class ProfitAndLossView(_Report):
    @extend_schema(
        parameters=[*RANGE, OpenApiParameter("branch", OpenApiTypes.UUID)],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request) -> Response:
        a, b = self.range(request)
        return Response(
            reports.profit_and_loss(
                current_org_id(request),
                date_from=a,
                date_to=b,
                branch_id=uuid_param(request, "branch"),
            )  # fmt: skip
        )


class BalanceSheetView(_Report):
    @extend_schema(
        parameters=[OpenApiParameter("as_of", OpenApiTypes.DATE)],
        responses={200: OpenApiTypes.OBJECT},
    )
    def get(self, request: Request) -> Response:
        as_of = _date_param(request, "as_of", business_today())
        return Response(reports.balance_sheet(current_org_id(request), as_of=as_of))


def _side(request: Request) -> str:
    side = request.query_params.get("side", "receivable")
    if side not in reports.SIDES:
        raise serializers.ValidationError({"side": "Use receivable or payable."})
    return side


class AgeingView(_Report):
    @extend_schema(
        parameters=[OpenApiParameter("side", OpenApiTypes.STR),
                    OpenApiParameter("as_of", OpenApiTypes.DATE)],
        responses={200: OpenApiTypes.OBJECT},
    )  # fmt: skip
    def get(self, request: Request) -> Response:
        as_of = _date_param(request, "as_of", business_today())
        return Response(reports.ageing(current_org_id(request), _side(request), as_of=as_of))


class OpenItemsView(_Report):
    @extend_schema(
        parameters=[OpenApiParameter("side", OpenApiTypes.STR),
                    OpenApiParameter("party", OpenApiTypes.UUID)],
        responses={200: OpenApiTypes.OBJECT},
    )  # fmt: skip
    def get(self, request: Request) -> Response:
        return Response({
            "items": reports.open_items(
                current_org_id(request), _side(request), party_id=uuid_param(request, "party")
            )
        })  # fmt: skip


class PartnerStatementView(_Report):
    @extend_schema(
        parameters=[*RANGE, OpenApiParameter("side", OpenApiTypes.STR),
                    OpenApiParameter("party", OpenApiTypes.UUID, required=True)],
        responses={200: OpenApiTypes.OBJECT},
    )  # fmt: skip
    def get(self, request: Request) -> Response:
        side = _side(request)
        org = current_org_id(request)
        model = Customer if side == "receivable" else Supplier
        party_id = uuid_param(request, "party")
        party = model.objects.filter(organization_id=org, pk=party_id).first() if party_id else None
        if party is None:
            raise serializers.ValidationError({"party": "Choose a customer or supplier."})
        a, b = self.range(request)
        data = reports.partner_statement(org, side, party_id=party.pk, date_from=a, date_to=b)
        return Response(data | {"party_id": str(party.pk), "party_name": party.name})


class InventoryReconciliationView(_Report):
    @extend_schema(responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        return Response(reports.inventory_reconciliation(current_org_id(request)))


class SourceReconciliationView(_Report):
    @extend_schema(parameters=RANGE, responses={200: OpenApiTypes.OBJECT})
    def get(self, request: Request) -> Response:
        a, b = self.range(request)
        return Response(
            reports.source_reconciliation(current_org_id(request), date_from=a, date_to=b)
        )


__all__ = [
    "CashBankKind",
    "DocumentStatus",
    "EventKind",
    "JournalKind",
    "PaymentDirection",
]
