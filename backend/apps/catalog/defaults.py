"""Units every organization starts with. Administrators can add more or archive these."""

from apps.organizations.models import Organization

from .models import UnitDimension, UnitOfMeasure

# code, name, Arabic name, dimension, decimal places allowed
DEFAULT_UNITS: list[tuple[str, str, str, str, int]] = [
    ("pc", "Piece", "قطعة", UnitDimension.COUNT, 0),
    ("box", "Box", "صندوق", UnitDimension.COUNT, 0),
    ("bag", "Bag", "كيس", UnitDimension.COUNT, 0),
    ("bundle", "Bundle", "حزمة", UnitDimension.COUNT, 0),
    ("roll", "Roll", "لفة", UnitDimension.COUNT, 0),
    ("set", "Set", "طقم", UnitDimension.COUNT, 0),
    ("m", "Metre", "متر", UnitDimension.LENGTH, 2),
    ("m2", "Square metre", "متر مربع", UnitDimension.AREA, 2),
    ("m3", "Cubic metre", "متر مكعب", UnitDimension.VOLUME, 2),
    ("l", "Litre", "لتر", UnitDimension.VOLUME, 2),
    ("gal", "Gallon", "جالون", UnitDimension.VOLUME, 0),
    ("kg", "Kilogram", "كيلوغرام", UnitDimension.WEIGHT, 3),
    ("t", "Tonne", "طن", UnitDimension.WEIGHT, 3),
]


def ensure_default_units(organization: Organization) -> int:
    existing = {
        code.lower()
        for code in UnitOfMeasure.objects.filter(organization=organization).values_list(
            "code", flat=True
        )
    }
    created = 0
    for code, name, name_ar, dimension, places in DEFAULT_UNITS:
        if code.lower() in existing:
            continue
        UnitOfMeasure.objects.create(
            organization=organization, code=code, name=name, name_ar=name_ar,
            dimension=dimension, decimal_places=places,
        )  # fmt: skip
        created += 1
    return created
