from django.apps import AppConfig


class CoreConfig(AppConfig):
    """Cross-cutting infrastructure: health checks, request IDs, logging, errors."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.core"
    label = "core"
