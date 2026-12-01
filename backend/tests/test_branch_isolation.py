"""Critical scenario 1: a user from Branch A cannot reach Branch B data, even by
editing IDs in API requests. Also covers cross-organization isolation."""

import pytest

from apps.audit.models import AuditEvent
from apps.organizations.models import Branch, StockLocation, Warehouse

pytestmark = pytest.mark.django_db


@pytest.fixture
def manager_a(make_user, make_role, branch_a):
    role = make_role(
        "branches.view", "branches.manage", "warehouses.view", "warehouses.manage",
        name="Branch admin",
    )  # fmt: skip
    return make_user("manager.a", (role, branch_a))


def test_list_shows_only_assigned_branch(client_for, manager_a, branch_a, branch_b) -> None:
    response = client_for(manager_a).get("/api/v1/branches/")
    assert response.status_code == 200
    assert [b["code"] for b in response.json()["results"]] == ["A"]


def test_other_branch_is_invisible_by_id(client_for, manager_a, branch_b) -> None:
    client = client_for(manager_a)
    assert client.get(f"/api/v1/branches/{branch_b.id}/").status_code == 404
    response = client.patch(f"/api/v1/branches/{branch_b.id}/", {"name": "hijacked"})
    assert response.status_code == 404
    branch_b.refresh_from_db()
    assert branch_b.name == "Branch B"


def test_can_update_own_branch_and_change_is_audited(client_for, manager_a, branch_a) -> None:
    response = client_for(manager_a).patch(
        f"/api/v1/branches/{branch_a.id}/", {"phone": "+974 4400 0000"}
    )
    assert response.status_code == 200
    event = AuditEvent.objects.get(action="branch.updated")
    assert event.actor == manager_a
    assert event.branch_id == branch_a.id
    assert event.metadata["changes"]["phone"] == {"from": "", "to": "+974 4400 0000"}
    assert event.request_id == response["X-Request-ID"]


def test_branch_scoped_manager_cannot_create_branches(client_for, manager_a) -> None:
    response = client_for(manager_a).post("/api/v1/branches/", {"code": "C", "name": "New"})
    assert response.status_code == 403
    assert not Branch.objects.filter(code="C").exists()


def test_warehouses_listed_only_for_own_branch(
    client_for, manager_a, warehouse_a, warehouse_b, central_warehouse
) -> None:
    response = client_for(manager_a).get("/api/v1/warehouses/")
    assert [w["code"] for w in response.json()["results"]] == ["WA"]


def test_cannot_create_warehouse_in_other_branch(client_for, manager_a, branch_b) -> None:
    response = client_for(manager_a).post(
        "/api/v1/warehouses/", {"code": "WX", "name": "Sneaky", "branch": str(branch_b.id)}
    )
    assert response.status_code == 403
    assert not Warehouse.objects.filter(code="WX").exists()


def test_cannot_move_own_warehouse_into_other_branch(
    client_for, manager_a, warehouse_a, branch_b
) -> None:
    response = client_for(manager_a).patch(
        f"/api/v1/warehouses/{warehouse_a.id}/", {"branch": str(branch_b.id)}
    )
    assert response.status_code == 403
    warehouse_a.refresh_from_db()
    assert warehouse_a.branch_id != branch_b.id


def test_branch_manager_cannot_create_central_warehouse(client_for, manager_a) -> None:
    response = client_for(manager_a).post("/api/v1/warehouses/", {"code": "WZ", "name": "Hub"})
    assert response.status_code == 403


def test_can_create_warehouse_and_location_in_own_branch(client_for, manager_a, branch_a) -> None:
    client = client_for(manager_a)
    response = client.post(
        "/api/v1/warehouses/", {"code": "wa2", "name": "Yard", "branch": str(branch_a.id)}
    )
    assert response.status_code == 201, response.json()
    assert response.json()["code"] == "WA2"  # codes are normalised to upper case
    warehouse_id = response.json()["id"]
    response = client.post(
        "/api/v1/stock-locations/", {"warehouse": warehouse_id, "code": "R1", "name": "Rack 1"}
    )
    assert response.status_code == 201, response.json()


def test_cannot_create_location_in_other_branch_warehouse(
    client_for, manager_a, warehouse_b
) -> None:
    response = client_for(manager_a).post(
        "/api/v1/stock-locations/", {"warehouse": str(warehouse_b.id), "code": "R1", "name": "R"}
    )
    assert response.status_code == 403
    assert not StockLocation.objects.exists()


def test_other_organization_ids_are_rejected_as_unknown(
    client_for, owner, other_org, other_branch
) -> None:
    client = client_for(owner)
    assert client.get(f"/api/v1/branches/{other_branch.id}/").status_code == 404
    response = client.post(
        "/api/v1/warehouses/", {"code": "W9", "name": "x", "branch": str(other_branch.id)}
    )
    assert response.status_code == 400
    assert "branch" in response.json()["error"]["details"]


def test_owner_sees_and_creates_everything(client_for, owner, branch_a, branch_b) -> None:
    client = client_for(owner)
    assert len(client.get("/api/v1/branches/").json()["results"]) == 2
    response = client.post("/api/v1/branches/", {"code": "c", "name": "Branch C"})
    assert response.status_code == 201
    duplicate = client.post("/api/v1/branches/", {"code": "C", "name": "Again"})
    assert duplicate.status_code == 400
    assert duplicate.json()["error"]["details"]["code"] == ["This code is already in use."]


def test_malformed_uuid_filter_is_a_400(client_for, owner) -> None:
    response = client_for(owner).get("/api/v1/warehouses/?branch=not-a-uuid")
    assert response.status_code == 400


def test_anonymous_requests_are_denied(client_for, branch_a) -> None:
    for url in ["/api/v1/branches/", "/api/v1/warehouses/", "/api/v1/users/", "/api/v1/roles/"]:
        assert client_for(None).get(url).status_code == 403, url


def test_user_without_organization_is_denied(client_for, make_user, make_role) -> None:
    from apps.accounts.models import User

    user = User.objects.create_user("floating", password="x" * 12)
    assert client_for(user).get("/api/v1/branches/").status_code == 403


def test_branches_cannot_be_deleted(client_for, owner, branch_a) -> None:
    response = client_for(owner).delete(f"/api/v1/branches/{branch_a.id}/")
    assert response.status_code in (403, 405)
    assert Branch.objects.filter(pk=branch_a.pk).exists()
