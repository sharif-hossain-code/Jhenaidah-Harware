"""Shared pieces for warehouse-scoped documents (stock and purchasing).

- Lists show only documents in warehouses where the caller holds the view
  permission; anything else answers 404.
- Every action names the permission it needs, and the view checks that the
  caller holds it *for the document's warehouse* before the service runs.
- Every state change is audited.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable, Iterable
from decimal import Decimal, InvalidOperation
from typing import Any

from django.db.models import Q, QuerySet
from django.http import HttpResponse
from rest_framework import mixins, serializers, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access.permissions import ActionPermission, current_org_id, require_scope
from apps.access.services import has_permission_anywhere, scoped_warehouses
from apps.audit.services import record_event
from apps.core.serializers import uuid_param
from apps.organizations.models import Warehouse

COST_FIELDS = {"unit_cost", "value", "landed_unit_cost", "average_cost", "unit_price",
               "line_total", "total", "net_unit_price", "freight"}  # fmt: skip


def can_view_cost(request: Request) -> bool:
    return has_permission_anywhere(request.user, "products.view_cost")


class CostHidingMixin:
    """Drop cost and price fields for callers without ``products.view_cost``."""

    context: dict[str, Any]
    cost_fields: set[str] = COST_FIELDS

    def to_representation(self, instance: Any) -> Any:
        data = super().to_representation(instance)  # type: ignore[misc]
        request = self.context.get("request")
        if request is not None and not can_view_cost(request):
            for key in self.cost_fields:
                data.pop(key, None)
        return data


class WarehouseDocumentViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[Any]
):
    """Subclasses set ``queryset``, ``serializer_class``, ``action_permissions``,
    ``view_permission``, ``audit_prefix`` and ``warehouse_fields``."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions: dict[str, str] = {}
    view_permission = "inventory.view"
    audit_prefix = ""
    # Fields naming the warehouse(s) a document belongs to; visible if any is in scope.
    warehouse_fields: tuple[str, ...] = ("warehouse",)
    status_filter = True

    def get_queryset(self) -> QuerySet[Any]:
        assert self.queryset is not None
        user = self.request.user
        allowed = scoped_warehouses(user, self.view_permission).values("id")
        condition = Q()
        for name in self.warehouse_fields:
            condition |= Q(**{f"{name}__in": allowed})
        qs = self.queryset.model._default_manager.filter(
            organization_id=current_org_id(self.request)
        ).filter(condition)
        qs = qs.select_related(*self.select_related_fields())
        if self.action == "list":
            qs = self.filter_list(qs)
        return qs

    def select_related_fields(self) -> list[str]:
        return [*self.warehouse_fields, "created_by"]

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        warehouse = uuid_param(self.request, "warehouse")
        if warehouse:
            condition = Q()
            for name in self.warehouse_fields:
                condition |= Q(**{f"{name}_id": warehouse})
            qs = qs.filter(condition)
        status = self.request.query_params.get("status")
        if status and self.status_filter:
            qs = qs.filter(status__in=status.split(","))
        search = (self.request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(number__icontains=search)
        return qs

    # --- helpers for actions ---------------------------------------------------

    def check_warehouse(self, code: str, warehouse: Warehouse) -> None:
        require_scope(self.request.user, code, warehouse=warehouse)

    def run(
        self,
        doc: Any,
        *,
        code: str,
        warehouse: Warehouse,
        step: Callable[[], Any],
        event: str,
        metadata: dict[str, Any] | None = None,
    ) -> Response:
        """Check scope, run the service step, audit it and return the fresh document."""
        self.check_warehouse(code, warehouse)
        result = step()
        target = result if result is not None and hasattr(result, "pk") else doc
        record_event(
            f"{self.audit_prefix}.{event}", actor=self.request.user, entity=target,
            branch_id=warehouse.branch_id, request=self.request, metadata=metadata or {},
        )  # fmt: skip
        fresh = self.get_queryset().get(pk=target.pk)
        return Response(self.get_serializer(fresh).data)

    def audit_created(self, doc: Any, warehouse: Warehouse, data: Any) -> None:
        record_event(
            f"{self.audit_prefix}.created", actor=self.request.user, entity=doc,
            branch_id=warehouse.branch_id, request=self.request, metadata={"values": data},
        )  # fmt: skip


def scoped_warehouse_field() -> Any:
    from apps.core.serializers import OrganizationScopedPKField

    return OrganizationScopedPKField(queryset=Warehouse.objects.all())


def csv_export(request: Request, filename: str, header: list[str],
               rows: Iterable[Iterable[Any]]) -> HttpResponse:  # fmt: skip
    """CSV download for report endpoints. Needs ``reports.export`` and is audited."""
    if not has_permission_anywhere(request.user, "reports.export"):
        raise PermissionDenied("You do not have permission to export reports.")
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(header)
    count = 0
    for row in rows:
        cells = []
        for value in row:
            text = "" if value is None else str(value)
            # Spreadsheet formula injection guard.
            if text[:1] in ("=", "+", "-", "@") and not _is_number(text):
                text = "'" + text
            cells.append(text)
        writer.writerow(cells)
        count += 1
    record_event("report.exported", actor=request.user, request=request,
                 metadata={"report": filename, "rows": count})  # fmt: skip
    response = HttpResponse(("﻿" + out.getvalue()).encode("utf-8"),
                            content_type="text/csv; charset=utf-8")  # fmt: skip
    response["Content-Disposition"] = f'attachment; filename="{filename}.csv"'
    return response


def _is_number(text: str) -> bool:
    try:
        Decimal(text)
    except InvalidOperation:
        return False
    return True


class LineListField(serializers.ListField):
    """A non-empty list of nested line inputs."""

    def __init__(self, child: serializers.Field, **kwargs: Any) -> None:
        kwargs.setdefault("min_length", 1)
        kwargs.setdefault("max_length", 500)
        super().__init__(child=child, **kwargs)


def qty_field(**kwargs: Any) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=18, decimal_places=4, **kwargs)


def price_field(**kwargs: Any) -> serializers.DecimalField:
    return serializers.DecimalField(max_digits=16, decimal_places=4, **kwargs)
