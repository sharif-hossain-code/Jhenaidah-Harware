"""The till receipt: a sale carries what the printed invoice needs (the branch's
contact details and footer, the company's Arabic name and a code per line), and
reading it does not run extra queries per line."""

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.catalog.models import Barcode

from .helpers import cash, checkout, line

pytestmark = pytest.mark.django_db


def test_receipt_shows_branch_details_and_line_barcodes(
    org, cashier, register_a, branch_a, warehouse_a, materials, stock_in, till, units, client_for
):
    org.name_ar = "الشركة التجريبية"
    org.save()
    branch_a.email = "info@example.com"
    branch_a.address_ar = "شارع المطار القديم"
    branch_a.receipt_footer = "Refund or exchange within 7 days."
    branch_a.receipt_footer_ar = "الإرجاع أو الاستبدال خلال 7 أيام."
    branch_a.save()
    tile, cement, rebar = materials["tile"], materials["cement"], materials["rebar"]
    Barcode.objects.create(organization=org, variant=tile, code="6290000000017")
    Barcode.objects.create(organization=org, variant=tile, code="6290000000024", unit=units["box"])
    Barcode.objects.create(organization=org, variant=cement, code="6290000000031")
    for item in (tile, cement, rebar):
        stock_in(item, warehouse_a, "100", "10.00")
    client, session = till(cashier, register_a)

    r = checkout(
        client,
        session,
        [line(tile, "1", unit=str(units["box"].pk)), line(tile, "1"), line(cement, "2")],
        [cash("122.40")],
        expected_total="122.40",
    )
    assert r.status_code == 201, r.content
    sale = r.json()
    assert sale["organization_name_ar"] == "الشركة التجريبية"
    assert sale["branch_email"] == "info@example.com"
    assert sale["branch_address_ar"] == "شارع المطار القديم"
    assert sale["receipt_footer"] == "Refund or exchange within 7 days."
    assert sale["receipt_footer_ar"] == "الإرجاع أو الاستبدال خلال 7 أيام."
    # The box barcode for a box, the item's own barcode otherwise.
    assert [ln["barcode"] for ln in sale["lines"]] == [
        "6290000000024",
        "6290000000017",
        "6290000000031",
    ]

    # An item without a barcode prints its SKU; more lines do not mean more queries.
    one = checkout(client, session, [line(rebar, "1")], [cash("3.20")]).json()
    assert one["lines"][0]["barcode"] == rebar.sku
    reader = client_for(cashier)
    counts = []
    for sale_id in (one["id"], sale["id"]):
        with CaptureQueriesContext(connection) as queries:
            assert reader.get(f"/api/v1/sales/{sale_id}/").status_code == 200
        counts.append(len(queries))
    assert counts[0] == counts[1]


def test_branch_receipt_details_are_editable(client_for, owner, branch_a):
    r = client_for(owner).patch(
        f"/api/v1/branches/{branch_a.pk}/",
        {"email": "shop@example.com", "receipt_footer": "Thank you"},
        format="json",
    )
    assert r.status_code == 200, r.content
    assert r.json()["email"] == "shop@example.com" and r.json()["receipt_footer"] == "Thank you"
    bad = client_for(owner).patch(
        f"/api/v1/branches/{branch_a.pk}/", {"email": "not-an-email"}, format="json"
    )
    assert bad.status_code == 400
