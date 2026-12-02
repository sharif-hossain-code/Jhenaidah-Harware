"""Sample delivery set-up for development: zones with their charges, drivers (one
with a login) and vehicles, and item weights so heavy-load fees and vehicle capacity
can be tried."""

from decimal import Decimal
from typing import Any

from apps.catalog.models import ProductVariant

from .models import DeliveryZone, Driver, Vehicle, VehicleKind

D = Decimal

ZONES = [
    # code, name, Arabic name, areas, Arabic areas, base fee, free over, heavy over kg, fee
    ("DOH", "Doha city", "مدينة الدوحة", "Al Sadd, West Bay, Msheireb, Al Dafna",
     "السد، الخليج الغربي، مشيرب، الدفنة", "30.00", "1000.00", "2000", "50.00"),
    ("RAY", "Al Rayyan", "الريان", "Al Rayyan, Muaither, Al Waab", "الريان، معيذر، الوعب",
     "40.00", "1500.00", "2000", "60.00"),
    ("IND", "Industrial Area", "المنطقة الصناعية", "Industrial Area streets 1 to 52",
     "شوارع المنطقة الصناعية 1 إلى 52", "50.00", None, "3000", "80.00"),
    ("WAK", "Al Wakrah", "الوكرة", "Al Wakrah, Al Wukair", "الوكرة، الوكير",
     "45.00", "1500.00", "2000", "60.00"),
]  # fmt: skip

WEIGHTS = {
    "CEM-OPC-50": "50",
    "RB-12-12M": "10.65",
    "TILE-6060-BG": "22",
    "PNT-EMU-WHT": "1.3",
    "PIPE-PVC-110": "1.6",
    "SCR-4X40": "0.004",
}


def seed_sample_delivery(org: Any, branches: dict[str, Any], users: dict[str, Any]) -> None:
    for i, (code, name, name_ar, areas, areas_ar, fee, free, heavy, heavy_fee) in enumerate(ZONES):
        DeliveryZone.objects.get_or_create(
            organization=org,
            code=code,
            defaults={
                "name": name,
                "name_ar": name_ar,
                "areas": areas,
                "areas_ar": areas_ar,
                "base_fee": D(fee),
                "free_over": D(free) if free else None,
                "heavy_over_kg": D(heavy),
                "heavy_fee": D(heavy_fee),
                "sort_order": i,
            },
        )
    for sku, kg in WEIGHTS.items():
        ProductVariant.objects.filter(organization=org, sku=sku, weight_kg=None).update(
            weight_kg=D(kg)
        )
    drivers = [
        ("DOH", "Rashid Khan", "+974 5500 1001", "QA-DL-10001", users.get("driver1")),
        ("DOH", "Imran Ali", "+974 5500 1002", "QA-DL-10002", None),
        ("IND", "Samir Haddad", "+974 5500 2001", "QA-DL-20001", None),
    ]
    for branch, name, phone, licence, user in drivers:
        Driver.objects.get_or_create(
            organization=org,
            name=name,
            defaults={
                "branch": branches[branch],
                "phone": phone,
                "licence_number": licence,
                "user": user,
            },
        )
    vehicles = [
        ("DOH", "123456", VehicleKind.PICKUP, "1500"),
        ("DOH", "234567", VehicleKind.FLATBED, "8000"),
        ("IND", "345678", VehicleKind.TRUCK, "5000"),
    ]
    for branch, plate, kind, capacity in vehicles:
        Vehicle.objects.get_or_create(
            organization=org,
            plate_number=plate,
            defaults={"branch": branches[branch], "kind": kind, "capacity_kg": D(capacity)},
        )
