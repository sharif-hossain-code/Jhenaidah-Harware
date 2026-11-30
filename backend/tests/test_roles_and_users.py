import pytest

from apps.access.models import Role, RoleAssignment
from apps.audit.models import AuditEvent

pytestmark = pytest.mark.django_db


@pytest.fixture
def user_admin(make_user, make_role):
    """Can manage users but holds no other permissions (for example an HR clerk)."""
    return make_user("hr", (make_role("users.view", "users.manage", name="User admin"), None))


def test_permission_catalog_is_listed_for_role_viewers(client_for, owner) -> None:
    response = client_for(owner).get("/api/v1/permissions/")
    assert response.status_code == 200
    codes = {p["code"] for p in response.json()}
    assert {"branches.view", "inventory.adjust", "accounting.lock_period"} <= codes


def test_default_roles_exist_and_are_system_roles(client_for, owner) -> None:
    roles = client_for(owner).get("/api/v1/roles/").json()
    names = {r["name"] for r in roles}
    assert {"Super Admin", "Business Owner", "Cashier", "Branch Manager"} <= names
    assert all(r["is_system"] for r in roles)


def test_owner_creates_and_edits_role_with_audit(client_for, owner) -> None:
    client = client_for(owner)
    response = client.post(
        "/api/v1/roles/", {"name": "Showroom lead", "permissions": ["sales.create"]}, format="json"
    )
    assert response.status_code == 201, response.json()
    role_id = response.json()["id"]
    response = client.patch(
        f"/api/v1/roles/{role_id}/",
        {"permissions": ["sales.create", "sales.discount"]},
        format="json",
    )
    assert response.status_code == 200
    event = AuditEvent.objects.get(action="role.updated")
    assert event.metadata["permissions_added"] == ["sales.discount"]


def test_system_role_cannot_be_renamed(client_for, owner, org) -> None:
    cashier = Role.objects.get(organization=org, name="Cashier")
    response = client_for(owner).patch(f"/api/v1/roles/{cashier.id}/", {"name": "Till"})
    assert response.status_code == 400


def test_role_management_needs_organization_wide_grant(
    client_for, make_user, make_role, branch_a
) -> None:
    user = make_user("local", (make_role("roles.view", "roles.manage"), branch_a))
    assert client_for(user).get("/api/v1/roles/").status_code == 403


def test_cannot_create_role_with_permissions_you_lack(client_for, make_user, make_role) -> None:
    user = make_user("roles", (make_role("roles.view", "roles.manage", "sales.create"), None))
    response = client_for(user).post(
        "/api/v1/roles/", {"name": "Boss", "permissions": ["accounting.post_journal"]},
        format="json",
    )  # fmt: skip
    assert response.status_code == 403
    assert "accounting.post_journal" in response.json()["error"]["message"]


def test_user_admin_cannot_grant_higher_role(client_for, user_admin, org) -> None:
    super_admin = Role.objects.get(organization=org, name="Super Admin")
    response = client_for(user_admin).post(
        f"/api/v1/users/{user_admin.id}/role-assignments/",
        {"role": str(super_admin.id), "scope_type": "organization"},
    )
    assert response.status_code == 403
    assert not RoleAssignment.objects.filter(user=user_admin, role=super_admin).exists()


def test_owner_assigns_branch_role_and_it_takes_effect(
    client_for, owner, make_user, org, branch_a
) -> None:
    cashier_role = Role.objects.get(organization=org, name="Cashier")
    target = make_user("new.cashier")
    client = client_for(owner)
    url = f"/api/v1/users/{target.id}/role-assignments/"
    response = client.post(
        url, {"role": str(cashier_role.id), "scope_type": "branch", "branch": str(branch_a.id)}
    )
    assert response.status_code == 201, response.json()
    duplicate = client.post(
        url, {"role": str(cashier_role.id), "scope_type": "branch", "branch": str(branch_a.id)}
    )
    assert duplicate.status_code == 400
    me = client_for(target).get("/api/v1/auth/me/").json()
    assert me["permissions"]["branches"][0]["code"] == "A"
    assert "sales.create" in me["permissions"]["branches"][0]["permissions"]
    assignment_id = response.json()["id"]
    assert client.delete(f"{url}{assignment_id}/").status_code == 204
    actions = list(AuditEvent.objects.values_list("action", flat=True))
    assert "role_assignment.created" in actions
    assert "role_assignment.deleted" in actions


@pytest.mark.parametrize(
    "payload",
    [
        {"scope_type": "branch"},
        {"scope_type": "organization", "branch": "BRANCH"},
        {"scope_type": "warehouse", "branch": "BRANCH"},
    ],
)
def test_assignment_scope_must_match_target(
    client_for, owner, make_user, org, branch_a, payload
) -> None:
    role = Role.objects.get(organization=org, name="Cashier")
    target = make_user("x")
    data = {"role": str(role.id), **payload}
    if data.get("branch") == "BRANCH":
        data["branch"] = str(branch_a.id)
    response = client_for(owner).post(f"/api/v1/users/{target.id}/role-assignments/", data)
    assert response.status_code == 400


def test_cannot_assign_role_from_another_organization(
    client_for, owner, make_user, other_org
) -> None:
    foreign = Role.objects.get(organization=other_org, name="Super Admin")
    target = make_user("x")
    response = client_for(owner).post(
        f"/api/v1/users/{target.id}/role-assignments/",
        {"role": str(foreign.id), "scope_type": "organization"},
    )
    assert response.status_code == 400


def test_users_in_other_organizations_are_invisible(
    client_for, owner, make_user, other_org
) -> None:
    outsider = make_user("outsider", organization=other_org)
    client = client_for(owner)
    usernames = [u["username"] for u in client.get("/api/v1/users/").json()["results"]]
    assert "outsider" not in usernames
    assert client.get(f"/api/v1/users/{outsider.id}/").status_code == 404
    assert client.get(f"/api/v1/users/{outsider.id}/role-assignments/").status_code == 404


def test_create_user_validates_password_and_never_returns_it(client_for, owner) -> None:
    client = client_for(owner)
    weak = client.post("/api/v1/users/", {"username": "new", "password": "123"})
    assert weak.status_code == 400
    response = client.post(
        "/api/v1/users/",
        {"username": "new", "password": "Good-pass-1234", "email": "new@example.com"},
    )
    assert response.status_code == 201
    assert "password" not in response.json()
    event = AuditEvent.objects.get(action="user.created")
    assert "Good-pass-1234" not in str(event.metadata)


def test_cannot_deactivate_yourself(client_for, owner) -> None:
    response = client_for(owner).patch(f"/api/v1/users/{owner.id}/", {"is_active": False})
    assert response.status_code == 403


def test_user_admin_cannot_manage_more_privileged_user(client_for, user_admin, owner) -> None:
    response = client_for(user_admin).patch(
        f"/api/v1/users/{owner.id}/", {"password": "Taken-over-123"}
    )
    assert response.status_code == 403
    owner.refresh_from_db()
    assert not owner.check_password("Taken-over-123")


def test_deactivation_is_audited(client_for, owner, make_user) -> None:
    staff = make_user("leaver")
    response = client_for(owner).patch(f"/api/v1/users/{staff.id}/", {"is_active": False})
    assert response.status_code == 200
    assert AuditEvent.objects.filter(action="user.deactivated", entity_id=str(staff.id)).exists()
