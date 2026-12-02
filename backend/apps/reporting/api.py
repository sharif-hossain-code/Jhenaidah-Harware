"""``/api/v1/reports/``: the list of reports, each report as JSON, CSV, XLSX or PDF,
and the five dashboards. Figures are defined in docs/development/KPI_DEFINITIONS.md."""

from __future__ import annotations

from typing import Any

from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers, viewsets
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.access.permissions import ActionPermission, current_org_id
from apps.access.services import has_permission_anywhere
from apps.audit.services import record_event
from apps.inventory.api_base import csv_export
from apps.organizations.models import Organization

from . import dashboards, exports, reports

FILTERS = [OpenApiParameter(n, str) for n in ("date_from", "date_to", "branch", "warehouse",
                                               "category", "channel", "days")]  # fmt: skip
FORMATS = {"json", "csv", "xlsx", "pdf"}


class ReportInfoSerializer(serializers.Serializer[Any]):
    key = serializers.CharField()
    title = serializers.CharField()
    filters = serializers.ListField(child=serializers.CharField())


class ReportResultSerializer(serializers.Serializer[Any]):
    key = serializers.CharField()
    title = serializers.CharField()
    date_from = serializers.DateField()
    date_to = serializers.DateField()
    filters = serializers.ListField(child=serializers.CharField())
    columns = serializers.ListField(child=serializers.DictField(child=serializers.CharField()))
    rows = serializers.ListField(child=serializers.DictField())
    totals = serializers.DictField()


class ReportViewSet(viewsets.ViewSet):
    """Each report also checks its own permissions and narrows rows to the user's
    branches or warehouses (see ``reports.REPORTS``)."""

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "reports.view", "retrieve": "reports.view"}
    lookup_value_regex = "[a-z-]+"

    @extend_schema(responses={200: ReportInfoSerializer(many=True)})
    def list(self, request: Request) -> Response:
        """The reports this user may open."""
        out = []
        for r in reports.REPORTS.values():
            try:
                reports.check_access(r, request.user)
            except PermissionDenied:
                continue
            out.append({"key": r.key, "title": r.title, "filters": r.filters})
        return Response(out)

    @extend_schema(
        parameters=[*FILTERS, OpenApiParameter("export", str, enum=sorted(FORMATS))],
        responses={200: ReportResultSerializer, (200, "text/csv"): OpenApiTypes.BINARY,
                   (200, "application/pdf"): OpenApiTypes.BINARY},
    )  # fmt: skip
    def retrieve(self, request: Request, pk: str | None = None) -> Any:
        f = reports.parse_filters(request, current_org_id(request))
        result = reports.run(pk or "", f)
        kind = request.query_params.get("export", "json")
        if kind not in FORMATS:
            raise serializers.ValidationError({"export": "Use csv, xlsx or pdf."})
        if kind == "json":
            return Response(result)
        name = f"{result['key']}-{result['date_from']}-{result['date_to']}"
        if kind == "csv":
            header, body, footer = exports.table(result)
            return csv_export(request, name, header, [*body, footer])
        if not has_permission_anywhere(request.user, "reports.export"):
            raise PermissionDenied("You do not have permission to export reports.")
        org = Organization.objects.get(pk=current_org_id(request))
        if kind == "xlsx":
            data, ctype = (
                exports.to_xlsx(result),
                ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            )
        else:
            data, ctype = exports.to_pdf(result, organization_name=org.name), "application/pdf"
        record_event(
            "report.exported",
            actor=request.user,
            request=request,
            metadata={"report": name, "rows": len(result["rows"]), "format": kind},
        )
        response = HttpResponse(data, content_type=ctype)
        response["Content-Disposition"] = f'attachment; filename="{name}.{kind}"'
        return response


class DashboardViewSet(viewsets.ViewSet):
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"retrieve": "reports.view"}
    lookup_value_regex = "[a-z]+"

    @extend_schema(parameters=FILTERS[:3], responses={200: OpenApiTypes.OBJECT})
    def retrieve(self, request: Request, pk: str | None = None) -> Response:
        """Key figures for ``sales``, ``stock``, ``purchasing``, ``customers`` or ``finance``."""
        f = reports.parse_filters(request, current_org_id(request))
        return Response(dashboards.build(pk or "", f))
