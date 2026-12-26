from __future__ import annotations

import ipaddress
import logging
from typing import Any

from django.conf import settings
from django.db import models
from django.http import HttpRequest

from apps.core.request_context import get_request_id

from .models import AuditEvent

logger = logging.getLogger("audit")

# Never written to audit metadata, whatever the caller passes.
_REDACTED_KEYS = {"password", "new_password", "old_password", "token", "secret", "csrf"}


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: ("[redacted]" if any(r in k.lower() for r in _REDACTED_KEYS) else _redact(v))
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_redact(v) for v in value]
    return value


def _client_ip(request: HttpRequest | None) -> str | None:
    if request is None:
        return None
    # Each proxy adds the address it was called from at the end of X-Forwarded-For, so only
    # the last TRUSTED_PROXY_COUNT entries can be believed; a visitor can write the rest.
    count = settings.TRUSTED_PROXY_COUNT
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if count > 0 and forwarded:
        address = forwarded.split(",")[-count:][0].strip()
        try:
            return str(ipaddress.ip_address(address))
        except ValueError:
            pass
    return request.META.get("REMOTE_ADDR") or None


def record_event(
    action: str,
    *,
    actor: Any = None,
    organization_id: Any = None,
    branch_id: Any = None,
    entity: models.Model | None = None,
    entity_type: str = "",
    entity_id: str = "",
    metadata: dict[str, Any] | None = None,
    request: HttpRequest | None = None,
    actor_label: str = "",
) -> AuditEvent:
    if actor is not None and not getattr(actor, "is_authenticated", False):
        actor = None
    if entity is not None:
        entity_type = entity_type or entity._meta.label_lower
        entity_id = entity_id or str(entity.pk)
    if organization_id is None and actor is not None:
        organization_id = actor.organization_id
    event = AuditEvent.objects.create(
        action=action,
        actor=actor,
        actor_label=actor_label or (actor.get_username() if actor is not None else ""),
        organization_id=organization_id,
        branch_id=branch_id,
        entity_type=entity_type,
        entity_id=entity_id,
        request_id=get_request_id() or "",
        ip_address=_client_ip(request),
        metadata=_redact(metadata or {}),
    )
    logger.info("audit %s", action, extra={"entity_type": entity_type, "entity_id": entity_id})
    return event


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Fields whose values changed, as ``{field: {"from": old, "to": new}}``."""
    return {
        key: {"from": before.get(key), "to": after.get(key)}
        for key in after
        if before.get(key) != after.get(key)
    }
