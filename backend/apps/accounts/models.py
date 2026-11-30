import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Project user model.

    Created in Phase 0 only so that ``AUTH_USER_MODEL`` is set before the first
    migration (Django cannot switch user models safely afterwards). Roles,
    branch scoping and profile fields are Phase 1 work (see ADR-0003).
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta(AbstractUser.Meta):  # type: ignore[name-defined]
        db_table = "accounts_user"
