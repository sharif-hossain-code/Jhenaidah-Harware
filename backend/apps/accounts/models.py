import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.organizations.models import Organization


class User(AbstractUser):
    """Staff user.

    Every non-superuser belongs to exactly one organization. What they can do,
    and where, comes from role assignments (``apps.access``), never from
    ``is_staff``. ``is_superuser`` is reserved for platform administration.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization, on_delete=models.PROTECT, null=True, blank=True, related_name="users"
    )
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=30, blank=True)
    preferred_language = models.CharField(
        max_length=5, choices=[("en", "English"), ("ar", "Arabic")], default="en"
    )

    class Meta(AbstractUser.Meta):  # type: ignore[name-defined]
        db_table = "accounts_user"
        constraints = [
            models.UniqueConstraint(
                models.functions.Lower("email"),
                condition=~models.Q(email=""),
                name="uniq_user_email_ci",
            ),
        ]
