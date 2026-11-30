from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import UUIDModel
from apps.organizations.models import Branch, Organization, Warehouse


class Permission(models.Model):
    """A granular permission key such as ``inventory.adjust``.

    Keys are defined in code (``apps.access.catalog``) and synced to the
    database by ``manage.py seed_access``. They are global, not per organization.
    """

    code = models.CharField(max_length=100, primary_key=True)
    module = models.CharField(max_length=50)
    description = models.CharField(max_length=255)

    class Meta:
        ordering = ["code"]

    def __str__(self) -> str:
        return self.code


class Role(UUIDModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="roles")
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=255, blank=True)
    # System roles are created by the seed command; their names cannot be changed.
    is_system = models.BooleanField(default=False)
    permissions = models.ManyToManyField(Permission, related_name="roles", blank=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint("organization", "name", name="uniq_role_name_per_org"),
        ]

    def __str__(self) -> str:
        return self.name


class ScopeType(models.TextChoices):
    ORGANIZATION = "organization", "Whole organization"
    BRANCH = "branch", "Branch"
    WAREHOUSE = "warehouse", "Warehouse"


class RoleAssignment(UUIDModel):
    """Grants a role to a user within a scope.

    - ``organization``: everywhere in the user's organization.
    - ``branch``: that branch, and the warehouses that belong to it.
    - ``warehouse``: that warehouse only.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="role_assignments"
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="assignments")
    scope_type = models.CharField(max_length=20, choices=ScopeType.choices)
    branch = models.ForeignKey(
        Branch, on_delete=models.PROTECT, null=True, blank=True, related_name="role_assignments"
    )
    warehouse = models.ForeignKey(
        Warehouse,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="role_assignments",
    )

    class Meta:
        ordering = ["created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(scope_type="organization", branch__isnull=True, warehouse__isnull=True)
                    | Q(scope_type="branch", branch__isnull=False, warehouse__isnull=True)
                    | Q(scope_type="warehouse", branch__isnull=True, warehouse__isnull=False)
                ),
                name="role_assignment_scope_matches_target",
            ),
            models.UniqueConstraint(
                "user",
                "role",
                "scope_type",
                "branch",
                "warehouse",
                nulls_distinct=False,
                name="uniq_role_assignment",
            ),
        ]

    def __str__(self) -> str:
        target = self.branch or self.warehouse or "organization"
        return f"{self.user} → {self.role} @ {target}"
