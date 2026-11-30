"""Sync permission keys from ``apps.access.catalog``; create default roles and units.

Safe to run repeatedly (it runs on every deploy). It never removes a
permission from a role an administrator has edited, never deletes roles and
never deletes permission keys that are still referenced.

    python manage.py seed_access                 # all organizations
    python manage.py seed_access --organization jhenaidah
"""

from typing import Any

from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction

from apps.access.catalog import DEFAULT_ROLES, PERMISSIONS
from apps.access.models import Permission, Role
from apps.catalog.defaults import ensure_default_units
from apps.organizations.models import Organization


def sync_permissions() -> tuple[int, int]:
    created = updated = 0
    for code, description in PERMISSIONS.items():
        perm, was_created = Permission.objects.get_or_create(
            code=code, defaults={"module": code.split(".")[0], "description": description}
        )
        if was_created:
            created += 1
            grant_new_permission_to_system_roles(perm)
        elif perm.description != description:
            perm.description = description
            perm.save(update_fields=["description"])
            updated += 1
    return created, updated


def grant_new_permission_to_system_roles(perm: Permission) -> None:
    """A key added by a later phase goes to the default roles that include it.

    This runs only when the key is first created, so later edits an
    administrator makes to a role are never undone.
    """
    names = [name for name, (_, codes) in DEFAULT_ROLES.items() if perm.code in codes]
    for role in Role.objects.filter(is_system=True, name__in=names):
        role.permissions.add(perm)


def ensure_default_roles(organization: Organization) -> int:
    created = 0
    for name, (description, codes) in DEFAULT_ROLES.items():
        role, was_created = Role.objects.get_or_create(
            organization=organization,
            name=name,
            defaults={"description": description, "is_system": True},
        )
        if was_created:
            role.permissions.set(Permission.objects.filter(code__in=codes))
            created += 1
    return created


class Command(BaseCommand):
    help = "Create/update permission keys and add missing default roles."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--organization", help="Organization slug (default: all)")

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        created, updated = sync_permissions()
        self.stdout.write(f"Permissions: {created} created, {updated} updated.")
        stale = Permission.objects.exclude(code__in=PERMISSIONS)
        for perm in stale:
            self.stdout.write(self.style.WARNING(f"Permission no longer in catalog: {perm.code}"))
        orgs = Organization.objects.all()
        if options["organization"]:
            orgs = orgs.filter(slug=options["organization"])
        for org in orgs:
            count = ensure_default_roles(org)
            units = ensure_default_units(org)
            self.stdout.write(f"{org.slug}: {count} default roles, {units} default units created.")
