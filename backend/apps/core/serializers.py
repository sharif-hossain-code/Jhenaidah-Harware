import uuid
from typing import Any

from django.db.models import QuerySet
from rest_framework import serializers
from rest_framework.request import Request


class OrganizationScopedPKField(serializers.PrimaryKeyRelatedField):  # type: ignore[type-arg,unused-ignore]
    """A related-object field that only resolves objects in the caller's organization.

    IDs from other organizations are reported as "does not exist", so the API
    never confirms that they exist.
    """

    def __init__(self, *, org_lookup: str = "organization_id", **kwargs: Any) -> None:
        self.org_lookup = org_lookup
        super().__init__(**kwargs)

    def get_queryset(self) -> QuerySet[Any]:
        queryset = super().get_queryset()
        assert queryset is not None
        request = self.context.get("request")
        org_id = getattr(getattr(request, "user", None), "organization_id", None)
        if org_id is None:
            return queryset.none()
        return queryset.filter(**{self.org_lookup: org_id})


def uuid_param(request: Request, name: str) -> uuid.UUID | None:
    """Parse an optional UUID query parameter, answering 400 when it is malformed."""
    raw = request.query_params.get(name)
    if not raw:
        return None
    try:
        return uuid.UUID(raw)
    except ValueError as exc:
        raise serializers.ValidationError({name: "Must be a valid UUID."}) from exc
