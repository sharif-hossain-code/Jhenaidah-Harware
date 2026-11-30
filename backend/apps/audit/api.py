from __future__ import annotations

from typing import Any

from django.db.models import QuerySet
from rest_framework import mixins, serializers, viewsets
from rest_framework.permissions import IsAuthenticated

from apps.access.permissions import ActionPermission, current_org_id
from apps.core.serializers import uuid_param

from .models import AuditEvent


class AuditEventSerializer(serializers.ModelSerializer[AuditEvent]):
    class Meta:
        model = AuditEvent
        fields = [
            "id", "occurred_at", "action", "actor", "actor_label", "entity_type",
            "entity_id", "branch", "request_id", "ip_address", "metadata",
        ]  # fmt: skip
        read_only_fields = fields


class AuditEventViewSet(
    mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet[AuditEvent]
):
    """Read-only. Audit events are never created, changed or deleted through the API."""

    serializer_class = AuditEventSerializer
    queryset = AuditEvent.objects.none()  # for schema generation; see get_queryset
    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions = {"list": "audit.view", "retrieve": "audit.view"}
    organization_wide_actions = set(action_permissions)

    def get_queryset(self) -> QuerySet[AuditEvent]:
        qs = AuditEvent.objects.filter(organization_id=current_org_id(self.request))
        params: Any = self.request.query_params
        if params.get("action"):
            qs = qs.filter(action__startswith=params["action"])
        if params.get("entity_type"):
            qs = qs.filter(entity_type=params["entity_type"])
        if params.get("entity_id"):
            qs = qs.filter(entity_id=params["entity_id"])
        actor = uuid_param(self.request, "actor")
        if actor:
            qs = qs.filter(actor_id=actor)
        return qs
