"""Gap-free, per-organization document numbers such as ``PO-000123``."""

from typing import Any

from django.db import IntegrityError, transaction

from .models import DocumentSequence


def next_number(organization_id: Any, prefix: str, width: int = 6) -> str:
    """Take the next number. Must run inside the transaction that saves the document."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("next_number() must run inside a transaction.")
    try:
        with transaction.atomic():
            DocumentSequence.objects.get_or_create(organization_id=organization_id, prefix=prefix)
    except IntegrityError:
        pass  # created concurrently; the locked read below sees it
    seq = DocumentSequence.objects.select_for_update().get(
        organization_id=organization_id, prefix=prefix
    )
    value = seq.next_value
    seq.next_value = value + 1
    seq.save(update_fields=["next_value"])
    return f"{prefix}-{value:0{width}d}"
