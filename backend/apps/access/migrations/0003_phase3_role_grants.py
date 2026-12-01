"""Give existing default roles the Phase 3 grants that use keys created in Phase 1.

``seed_access`` adds a *new* key to the default roles that list it, but never
changes roles afterwards. These keys already existed, so this one-off migration
adds them once. It runs a single time, so later edits by administrators stand.
"""

from django.db import migrations

ADDITIONS = {
    "Branch Manager": ["inventory.receive"],
    "Warehouse Supervisor": ["inventory.adjust"],
    "Inventory Manager": ["reports.view", "reports.export"],
}


def forward(apps, schema_editor):  # type: ignore[no-untyped-def]
    Role = apps.get_model("access", "Role")
    Permission = apps.get_model("access", "Permission")
    for name, codes in ADDITIONS.items():
        perms = list(Permission.objects.filter(code__in=codes))
        for role in Role.objects.filter(is_system=True, name=name):
            role.permissions.add(*perms)


class Migration(migrations.Migration):
    dependencies = [("access", "0002_initial")]

    operations = [migrations.RunPython(forward, migrations.RunPython.noop)]
