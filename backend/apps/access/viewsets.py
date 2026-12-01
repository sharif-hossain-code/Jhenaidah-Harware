"""Base viewset for organization-level records (catalogue, customers, suppliers, prices).

These records belong to the organization, not to one branch. Reading needs the
view permission in any scope; every write needs the manage permission
organization-wide. Rows from other organizations are invisible (404).
"""

from __future__ import annotations

from typing import Any

from django.db import IntegrityError, transaction
from django.db.models import Model, QuerySet
from rest_framework import mixins, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from apps.audit.services import diff, record_event

from .permissions import ActionPermission, current_org_id


def crud_permissions(view: str, manage: str, **extra: str) -> dict[str, str]:
    return {
        "list": view,
        "retrieve": view,
        "create": manage,
        "update": manage,
        "partial_update": manage,
        **extra,
    }


class OrganizationModelViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    mixins.UpdateModelMixin,
    viewsets.GenericViewSet[Any],
):
    """List/retrieve/create/update with audit events and organization filtering.

    Subclasses set ``queryset`` (unfiltered), ``serializer_class``,
    ``action_permissions``, ``audit_prefix`` and, when the model has no
    ``organization`` column, ``org_lookup`` (e.g. ``"product__organization_id"``).
    Add ``ArchiveActionsMixin`` for ``archive``/``unarchive`` actions (``is_active``).
    """

    permission_classes = [IsAuthenticated, ActionPermission]
    action_permissions: dict[str, str] = {}
    organization_wide_actions = {
        "create", "update", "partial_update", "destroy", "archive", "unarchive",
    }  # fmt: skip
    audit_prefix = ""
    org_lookup = "organization_id"
    sets_organization = True

    def get_queryset(self) -> QuerySet[Any]:
        assert self.queryset is not None
        org_id = current_org_id(self.request)
        qs = self.queryset.model._default_manager.filter(**{self.org_lookup: org_id})
        return self.filter_list(qs.select_related(*self.select_related_fields()))

    def select_related_fields(self) -> list[str]:
        return []

    def filter_list(self, qs: QuerySet[Any]) -> QuerySet[Any]:
        active = self.request.query_params.get("is_active")
        if active in ("true", "false") and hasattr(qs.model, "is_active"):
            qs = qs.filter(is_active=active == "true")
        return qs

    # --- audited writes -----------------------------------------------------

    def save_kwargs(self) -> dict[str, Any]:
        if self.sets_organization:
            return {"organization_id": current_org_id(self.request)}
        return {}

    def perform_create(self, serializer: Any) -> None:
        with transaction.atomic():
            obj = _save(serializer, **self.save_kwargs())
            record_event(
                f"{self.audit_prefix}.created", actor=self.request.user, entity=obj,
                request=self.request, metadata={"values": serializer.data},
            )  # fmt: skip

    def perform_update(self, serializer: Any) -> None:
        with transaction.atomic():
            before = type(serializer)(
                serializer.instance, context=self.get_serializer_context()
            ).data
            obj = _save(serializer)
            changes = diff(before, serializer.data)
            if changes:
                record_event(
                    f"{self.audit_prefix}.updated", actor=self.request.user, entity=obj,
                    request=self.request, metadata={"changes": changes},
                )  # fmt: skip

    def perform_destroy(self, instance: Model) -> None:
        with transaction.atomic():
            values = self.get_serializer(instance).data
            entity_id = str(instance.pk)
            instance.delete()
            record_event(
                f"{self.audit_prefix}.deleted", actor=self.request.user,
                entity_type=instance._meta.label_lower, entity_id=entity_id,
                request=self.request, metadata={"values": values},
            )  # fmt: skip


class ArchiveActionsMixin:
    """``POST .../{id}/archive/`` and ``.../unarchive/``. Records are never deleted."""

    audit_prefix: str
    get_object: Any
    get_serializer: Any

    def _set_active(self, request: Request, active: bool) -> Response:
        obj = self.get_object()
        if obj.is_active != active:
            obj.is_active = active
            obj.save(update_fields=["is_active", "updated_at"])
            record_event(
                f"{self.audit_prefix}.{'unarchived' if active else 'archived'}",
                actor=request.user,
                entity=obj,
                request=request,
            )
        return Response(self.get_serializer(obj).data)

    @action(detail=True, methods=["post"])
    def archive(self, request: Request, pk: Any = None) -> Response:
        return self._set_active(request, False)

    @action(detail=True, methods=["post"])
    def unarchive(self, request: Request, pk: Any = None) -> Response:
        return self._set_active(request, True)


def _save(serializer: Any, **kwargs: Any) -> Any:
    """Save, turning a uniqueness race into a 400 instead of a 500."""
    try:
        with transaction.atomic():
            return serializer.save(**kwargs)
    except IntegrityError as exc:
        raise serializers.ValidationError(
            {"non_field_errors": ["This conflicts with an existing record."]}
        ) from exc
