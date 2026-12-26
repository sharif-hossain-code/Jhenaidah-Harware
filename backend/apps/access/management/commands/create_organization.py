"""Create the organization and its owner's login on a new production database
(docs/operations/DEPLOYMENT.md, "First deployment").

    python manage.py create_organization --slug jhenaidah \
        --name "Jhenaidah Building Materials & Hardware" \
        --owner-username owner --owner-email owner@example.qa

The owner's password is asked for twice (or read from ``OWNER_PASSWORD`` for scripted
set-ups) and must pass the password rules. The command adds the permission catalogue,
the default roles and the default units, and gives the owner the Business Owner role
for the whole organization. Branches, warehouses and staff are then set up in the ERP.
It refuses to run for a slug that already exists.
"""

import getpass
import os
from typing import Any

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.db import transaction

from apps.access.models import Role, RoleAssignment, ScopeType
from apps.accounts.models import User
from apps.audit.services import record_event
from apps.catalog.defaults import ensure_default_units
from apps.organizations.models import Organization

from .seed_access import ensure_default_roles, sync_permissions


class Command(BaseCommand):
    help = "Create an organization with its default roles and units, and its owner's login."

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("--slug", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--name-ar", default="")
        parser.add_argument("--owner-username", required=True)
        parser.add_argument("--owner-email", required=True)
        parser.add_argument("--owner-name", default="")

    def handle(self, *args: Any, **options: Any) -> None:
        if Organization.objects.filter(slug=options["slug"]).exists():
            raise CommandError(f"Organization {options['slug']!r} already exists.")
        if User.objects.filter(username=options["owner_username"]).exists():
            raise CommandError(f"User {options['owner_username']!r} already exists.")
        password = os.environ.get("OWNER_PASSWORD") or self._ask_password()
        candidate = User(username=options["owner_username"], email=options["owner_email"])
        try:
            validate_password(password, candidate)
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc

        with transaction.atomic():
            sync_permissions()
            org = Organization.objects.create(
                slug=options["slug"], name=options["name"], name_ar=options["name_ar"]
            )
            ensure_default_roles(org)
            ensure_default_units(org)
            owner = User(
                username=options["owner_username"],
                email=options["owner_email"],
                first_name=options["owner_name"],
                organization=org,
            )
            owner.set_password(password)
            owner.save()
            RoleAssignment.objects.create(
                user=owner,
                role=Role.objects.get(organization=org, name="Business Owner"),
                scope_type=ScopeType.ORGANIZATION,
            )
            record_event(
                "organization.created",
                actor=owner,
                organization_id=org.pk,
                entity=org,
                metadata={"slug": org.slug, "owner": owner.username},
            )
        self.stdout.write(
            self.style.SUCCESS(
                f"Created {org.name} ({org.slug}). Sign in as {owner.username} to add "
                "branches, warehouses and staff."
            )
        )

    def _ask_password(self) -> str:
        first = getpass.getpass("Owner's password: ")
        if first != getpass.getpass("Again: "):
            raise CommandError("The passwords do not match.")
        return first
