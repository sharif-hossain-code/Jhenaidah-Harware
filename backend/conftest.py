"""Project-wide fixtures: two organizations, two branches, scoped users."""

from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import pytest
from celery._state import _set_task_join_will_block
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.access.management.commands.seed_access import ensure_default_roles, sync_permissions
from apps.access.models import Permission, Role, RoleAssignment, ScopeType
from apps.accounts.models import User
from apps.catalog.defaults import ensure_default_units
from apps.catalog.models import Product, ProductVariant, UnitConversion, UnitOfMeasure
from apps.organizations.models import Branch, Organization, Warehouse

PASSWORD = "Str0ng-test-pass!"


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    cache.clear()  # throttling state


@pytest.fixture(autouse=True)
def _reset_celery_join_guard() -> Iterator[None]:
    """Eager tasks set Celery's process-wide "inside a task" flag while they run and
    restore it afterwards. Threads that queue eager tasks at the same time (the
    concurrency tests) can restore it in the wrong order and leave it on, which makes
    a later ``result.get()`` fail. Reset it so no test inherits another's state."""
    yield
    _set_task_join_will_block(False)


@pytest.fixture
def org(db: Any) -> Organization:
    sync_permissions()
    organization = Organization.objects.create(name="Jhenaidah", slug="jhenaidah")
    ensure_default_roles(organization)
    ensure_default_units(organization)
    return organization


@pytest.fixture
def other_org(org: Organization) -> Organization:
    organization = Organization.objects.create(name="Other Co", slug="other")
    ensure_default_roles(organization)
    ensure_default_units(organization)
    return organization


@pytest.fixture
def branch_a(org: Organization) -> Branch:
    return Branch.objects.create(organization=org, code="A", name="Branch A")


@pytest.fixture
def branch_b(org: Organization) -> Branch:
    return Branch.objects.create(organization=org, code="B", name="Branch B")


@pytest.fixture
def warehouse_a(org: Organization, branch_a: Branch) -> Warehouse:
    return Warehouse.objects.create(organization=org, branch=branch_a, code="WA", name="WH A")


@pytest.fixture
def warehouse_b(org: Organization, branch_b: Branch) -> Warehouse:
    return Warehouse.objects.create(organization=org, branch=branch_b, code="WB", name="WH B")


@pytest.fixture
def central_warehouse(org: Organization) -> Warehouse:
    return Warehouse.objects.create(organization=org, code="WC", name="Central")


@pytest.fixture
def other_branch(other_org: Organization) -> Branch:
    return Branch.objects.create(organization=other_org, code="X", name="Other branch")


@pytest.fixture
def make_role(org: Organization) -> Callable[..., Role]:
    def _make(*codes: str, name: str | None = None, organization: Any = None) -> Role:
        role = Role.objects.create(
            organization=organization or org, name=name or "role-" + "-".join(codes)
        )
        role.permissions.set(Permission.objects.filter(code__in=codes))
        return role

    return _make


@pytest.fixture
def make_user(org: Organization) -> Callable[..., User]:
    def _make(
        username: str,
        *assignments: tuple[Role, Any],
        organization: Any = None,
        **fields: Any,
    ) -> User:
        user = User.objects.create_user(
            username, password=PASSWORD, organization=organization or org, **fields
        )
        for role, target in assignments:
            scope: dict[str, Any]
            if target is None:
                scope = {"scope_type": ScopeType.ORGANIZATION}
            elif isinstance(target, Branch):
                scope = {"scope_type": ScopeType.BRANCH, "branch": target}
            else:
                scope = {"scope_type": ScopeType.WAREHOUSE, "warehouse": target}
            RoleAssignment.objects.create(user=user, role=role, **scope)
        return user

    return _make


@pytest.fixture
def owner(org: Organization, make_user: Callable[..., User]) -> User:
    role = Role.objects.get(organization=org, name="Business Owner")
    return make_user("owner", (role, None), email="owner@example.com")


@pytest.fixture
def client_for() -> Callable[[User | None], APIClient]:
    """A session-authenticated API client for ``user`` (anonymous for ``None``)."""

    def _client(user: User | None) -> APIClient:
        client = APIClient()
        if user is not None:
            client.force_login(user)
        return client

    return _client


# --- Catalogue ---------------------------------------------------------------


@pytest.fixture
def units(org: Organization) -> dict[str, UnitOfMeasure]:
    return {u.code: u for u in UnitOfMeasure.objects.filter(organization=org)}


def make_item(
    org: Organization,
    units: dict[str, UnitOfMeasure],
    sku: str,
    name: str,
    base: str,
    conversions: dict[str, str] | None = None,
    **variant_fields: Any,
) -> ProductVariant:
    """A one-variant product with ``{unit_code: factor}`` conversions."""
    product = Product.objects.create(organization=org, name=name, base_unit=units[base])
    for code, factor in (conversions or {}).items():
        UnitConversion.objects.create(product=product, unit=units[code], factor=Decimal(factor))
    return ProductVariant.objects.create(
        organization=org, product=product, sku=sku, **variant_fields
    )


@pytest.fixture
def materials(org: Organization, units: dict[str, UnitOfMeasure]) -> dict[str, ProductVariant]:
    """Representative building materials (section 7.2)."""
    return {
        # 1 box of 60x60 tiles covers 1.44 m² (4 tiles).
        "tile": make_item(
            org,
            units,
            "TILE-6060-BG",
            "Floor tile 60x60 Beige",
            "m2",
            {"box": "1.44"},
            retail_price=Decimal("35.0000"),
            wholesale_price=Decimal("30.0000"),
            minimum_price=Decimal("28.0000"),
            standard_cost=Decimal("22.5000"),
        ),
        # Cement is counted in 50 kg bags; 20 bags make a tonne.
        "cement": make_item(
            org,
            units,
            "CEM-OPC-50",
            "Portland cement 50 kg",
            "bag",
            {"t": "20"},
            retail_price=Decimal("18.5000"),
        ),
        # 12 mm rebar, counted in kg. A 12 m bar weighs 10.656 kg; a bundle is 10 bars.
        "rebar": make_item(
            org,
            units,
            "RB-12-12M",
            "Steel rebar 12 mm x 12 m",
            "kg",
            {"pc": "10.656", "bundle": "106.56", "t": "1000"},
            retail_price=Decimal("3.2000"),
        ),
        # Cable sold by the metre or in 100 m rolls.
        "cable": make_item(
            org,
            units,
            "CBL-2.5-RD",
            "Cable 2.5 mm² red",
            "m",
            {"roll": "100"},
            retail_price=Decimal("2.7500"),
        ),
        # Paint in litres; 1 US gallon = 3.785412 l (6 decimal places).
        "paint": make_item(
            org,
            units,
            "PNT-EMU-WHT",
            "Emulsion paint white",
            "l",
            {"gal": "3.785412"},
            retail_price=Decimal("12.0000"),
        ),
        # Screws by the piece or in boxes of 100.
        "screw": make_item(
            org,
            units,
            "SCR-4X40",
            "Wood screw 4x40",
            "pc",
            {"box": "100"},
            retail_price=Decimal("0.1500"),
        ),
        # Sand in cubic metres; 1 t of dry sand is 0.625 m³.
        "sand": make_item(
            org,
            units,
            "SND-WASHED",
            "Washed sand",
            "m3",
            {"t": "0.625"},
            retail_price=Decimal("95.0000"),
        ),
        # PVC pipe by the metre or as 6 m pieces.
        "pipe": make_item(
            org,
            units,
            "PIPE-PVC-110",
            "PVC pipe 110 mm",
            "m",
            {"pc": "6"},
            retail_price=Decimal("14.0000"),
        ),
    }


# --- Stock (Phase 3) -----------------------------------------------------------------


@pytest.fixture
def role(org: Organization) -> Callable[[str], Role]:
    """A default role of ``org`` by name."""
    return lambda name: Role.objects.get(organization=org, name=name)


@pytest.fixture
def stock_in(owner: User) -> Callable[..., Any]:
    """Post opening stock: ``stock_in(variant, warehouse, "10", "5.00", lot=...)``."""
    from apps.inventory.models import MovementType
    from apps.inventory.services import MovementLine, default_location, post_movements

    def _in(variant: ProductVariant, warehouse: Warehouse, qty: str, cost: str = "1",
            **kwargs: Any) -> Any:  # fmt: skip
        location = kwargs.pop("location", None) or default_location(warehouse)
        (movement,) = post_movements(
            [MovementLine(location, variant, Decimal(qty), MovementType.OPENING,
                          unit_cost=Decimal(cost), **kwargs)],
            user=owner,
        )  # fmt: skip
        return movement

    return _in
