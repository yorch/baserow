from django.shortcuts import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.database.table.operations import (
    CreateRowDatabaseTableOperationType,
    ListRowsDatabaseTableOperationType,
)
from baserow.contrib.rbac.models import RoleAssignment, WorkspaceScopedInvitation
from baserow.core.handler import CoreHandler
from baserow.core.models import WorkspaceInvitation, WorkspaceInvitationLink

from .helpers import assign, auth, can, setup


def invitations_url(ws):
    return reverse("api:role:scoped_invitations", kwargs={"workspace_id": ws.id})


def links_url(ws):
    return reverse("api:role:scoped_invitation_links", kwargs={"workspace_id": ws.id})


@pytest.mark.django_db
def test_scoped_invitation_lifecycle(api_client, data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    headers = auth(data_fixture, s["admin"])

    response = api_client.post(
        invitations_url(ws),
        {
            "email": "Guest@example.com",
            "role": "EDITOR",
            "scope_type": "database_table",
            "scope_id": table.id,
        },
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    assert body["email"] == "guest@example.com"
    assert body["role"] == "EDITOR"
    assert body["scope_type"] == "database_table"
    assert body["scope_id"] == table.id
    invitation = WorkspaceInvitation.objects.get(email="guest@example.com")
    assert invitation.permissions == "NO_ROLE_LOW_PRIORITY"

    response = api_client.get(
        invitations_url(ws) + f"?scope_type=database_table&scope_id={table.id}",
        **headers,
    )
    assert [i["email"] for i in response.json()] == ["guest@example.com"]

    # Updating the role.
    url = reverse(
        "api:role:scoped_invitation", kwargs={"scoped_invitation_id": body["id"]}
    )
    response = api_client.patch(url, {"role": "VIEWER"}, format="json", **headers)
    assert response.status_code == HTTP_200_OK
    assert response.json()["role"] == "VIEWER"

    # Accepting the invitation gives the role on the scope only.
    guest = data_fixture.create_user(email="guest@example.com")
    CoreHandler().accept_workspace_invitation(guest, invitation)
    assert can(guest, ListRowsDatabaseTableOperationType.type, ws, table)
    assert not can(guest, CreateRowDatabaseTableOperationType.type, ws, table)
    other = data_fixture.create_database_table(database=s["database"])
    assert not can(guest, ListRowsDatabaseTableOperationType.type, ws, other)


@pytest.mark.django_db
def test_scoped_invitation_keeps_the_role_of_a_pending_invitation(
    api_client, data_fixture
):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    CoreHandler().create_workspace_invitation(
        s["admin"], ws, "pending@example.com", "VIEWER"
    )
    for scope_type, scope_id in (
        ("database_table", s["table"].id),
        ("application", s["database"].id),
    ):
        response = api_client.post(
            invitations_url(ws),
            {
                "email": "pending@example.com",
                "role": "EDITOR",
                "scope_type": scope_type,
                "scope_id": scope_id,
            },
            format="json",
            **headers,
        )
        assert response.status_code == HTTP_200_OK, response.json()
    invitation = WorkspaceInvitation.objects.get(email="pending@example.com")
    assert invitation.permissions == "VIEWER"
    assert WorkspaceScopedInvitation.objects.filter(invitation=invitation).count() == 2

    # The same scope again updates its role.
    api_client.post(
        invitations_url(ws),
        {
            "email": "pending@example.com",
            "role": "BUILDER",
            "scope_type": "database_table",
            "scope_id": s["table"].id,
        },
        format="json",
        **headers,
    )
    assert WorkspaceScopedInvitation.objects.filter(invitation=invitation).count() == 2


@pytest.mark.django_db
def test_scoped_invitation_errors(api_client, data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    headers = auth(data_fixture, s["admin"])

    def post(payload, who=headers):
        return api_client.post(
            invitations_url(ws),
            {
                "email": "a@example.com",
                "role": "VIEWER",
                "scope_type": "database_table",
                "scope_id": table.id,
                **payload,
            },
            format="json",
            **who,
        )

    assert post({"email": s["viewer"].email}).json()["error"] == (
        "ERROR_GROUP_USER_ALREADY_EXISTS"
    )
    assert post({"role": "NOPE"}).json()["error"] == "ERROR_ROLE_DOES_NOT_EXIST"
    assert post({"scope_id": 99999}).json()["error"] == "ERROR_SCOPE_DOES_NOT_EXIST"
    assert post({"scope_type": "workspace", "scope_id": ws.id}).json()["error"] == (
        "ERROR_SCOPE_DOES_NOT_EXIST"
    )
    # Views only carry roles when they are restricted, which they aren't here.
    assert post({"scope_type": "database_view", "scope_id": s["view"].id}).json()[
        "error"
    ] == ("ERROR_SCOPE_DOES_NOT_EXIST")
    assert (
        post({}, auth(data_fixture, s["editor"])).status_code == HTTP_401_UNAUTHORIZED
    )
    assert not WorkspaceInvitation.objects.filter(email="a@example.com").exists()


@pytest.mark.django_db
def test_trashed_scope_is_skipped_when_accepting(data_fixture):
    from baserow.contrib.database.table.handler import TableHandler

    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    from baserow.contrib.rbac.roles import role_cache
    from baserow.contrib.rbac.scoped import ScopedInvitationHandler

    scoped = ScopedInvitationHandler().create_scoped_invitation(
        s["admin"], ws, "late@example.com", role_cache.by_uid("EDITOR"), table
    )
    TableHandler().delete_table(s["admin"], table)

    guest = data_fixture.create_user(email="late@example.com")
    CoreHandler().accept_workspace_invitation(guest, scoped.invitation)
    assert not RoleAssignment.objects.exists()


@pytest.mark.django_db
def test_delete_scoped_invitation(api_client, data_fixture):
    s = setup(data_fixture)
    headers = auth(data_fixture, s["admin"])
    response = api_client.post(
        invitations_url(s["workspace"]),
        {
            "email": "x@example.com",
            "role": "VIEWER",
            "scope_type": "application",
            "scope_id": s["database"].id,
        },
        format="json",
        **headers,
    )
    url = reverse(
        "api:role:scoped_invitation",
        kwargs={"scoped_invitation_id": response.json()["id"]},
    )
    assert api_client.delete(url, **headers).status_code == HTTP_204_NO_CONTENT
    response = api_client.delete(url, **headers)
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_SCOPED_INVITATION_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_scoped_invitation_link_lifecycle(api_client, data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    headers = auth(data_fixture, s["admin"])

    response = api_client.post(
        links_url(ws),
        {
            "name": "Table link",
            "permissions": "EDITOR",
            "scope_type": "database_table",
            "scope_id": table.id,
        },
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    link_id = response.json()["id"]
    assert response.json()["permissions"] == "EDITOR"
    assert response.json()["scope_type"] == "database_table"

    response = api_client.get(
        links_url(ws) + f"?scope_type=database_table&scope_id={table.id}", **headers
    )
    assert [link["id"] for link in response.json()] == [link_id]

    url = reverse(
        "api:role:scoped_invitation_link", kwargs={"invitation_link_id": link_id}
    )
    response = api_client.patch(
        url,
        {"name": "Renamed", "permissions": "VIEWER", "password": "a-long-password"},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["permissions"] == "VIEWER"
    assert response.json()["has_password"] is True

    # Joining gives the role on the scope only, with "no role" in the workspace.
    link = WorkspaceInvitationLink.objects.get(id=link_id)
    newcomer = data_fixture.create_user()
    workspace_user = CoreHandler().join_workspace_via_invitation_link(newcomer, link)
    assert workspace_user.permissions == "NO_ROLE_LOW_PRIORITY"
    assert can(newcomer, ListRowsDatabaseTableOperationType.type, ws, table)
    assert not can(newcomer, CreateRowDatabaseTableOperationType.type, ws, table)

    assert api_client.delete(url, **headers).status_code == HTTP_204_NO_CONTENT
    # Who joined keeps their role.
    assert can(newcomer, ListRowsDatabaseTableOperationType.type, ws, table)


@pytest.mark.django_db
def test_scoped_invitation_link_never_lowers_a_role(data_fixture):
    from baserow.contrib.rbac.roles import role_cache
    from baserow.contrib.rbac.scoped import ScopedInvitationHandler

    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    link = ScopedInvitationHandler().create_scoped_invitation_link(
        s["admin"], ws, table, role_cache.by_uid("VIEWER")
    )
    # An editor of the workspace stays editor.
    CoreHandler().join_workspace_via_invitation_link(s["editor"], link)
    assert can(s["editor"], CreateRowDatabaseTableOperationType.type, ws, table)
    assert not RoleAssignment.objects.filter(subject_id=s["editor"].id).exists()

    # A viewer is raised on the table.
    link = ScopedInvitationHandler().create_scoped_invitation_link(
        s["admin"], ws, table, role_cache.by_uid("EDITOR")
    )
    CoreHandler().join_workspace_via_invitation_link(s["viewer"], link)
    assert can(s["viewer"], CreateRowDatabaseTableOperationType.type, ws, table)


@pytest.mark.django_db
def test_scoped_invitation_link_errors(api_client, data_fixture):
    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    headers = auth(data_fixture, s["admin"])

    def post(payload):
        return api_client.post(
            links_url(ws),
            {
                "permissions": "EDITOR",
                "scope_type": "database_table",
                "scope_id": table.id,
                **payload,
            },
            format="json",
            **headers,
        )

    for uid in ("NO_ACCESS", "NO_ROLE_LOW_PRIORITY"):
        response = post({"permissions": uid})
        assert response.status_code == HTTP_400_BAD_REQUEST
        assert response.json()["error"] == "ERROR_INVALID_WORKSPACE_ROLE"
    assert post({"permissions": "NOPE"}).json()["error"] == "ERROR_ROLE_DOES_NOT_EXIST"
    assert post({"scope_id": 99999}).json()["error"] == "ERROR_SCOPE_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_data_of_a_deleted_scope_is_removed(data_fixture):
    from baserow.contrib.database.table.handler import TableHandler
    from baserow.contrib.rbac.roles import role_cache
    from baserow.contrib.rbac.scoped import ScopedInvitationHandler
    from baserow.core.trash.handler import TrashHandler

    s = setup(data_fixture)
    ws, table = s["workspace"], s["table"]
    assign(ws, s["viewer"], "EDITOR", table)
    handler = ScopedInvitationHandler()
    handler.create_scoped_invitation(
        s["admin"], ws, "x@example.com", role_cache.by_uid("VIEWER"), table
    )
    handler.create_scoped_invitation_link(
        s["admin"], ws, table, role_cache.by_uid("VIEWER")
    )

    TableHandler().delete_table(s["admin"], table)
    # Trashing keeps the data, which is hidden and skipped.
    assert RoleAssignment.objects.count() == 1
    TrashHandler.empty(s["admin"], ws.id, None)
    TrashHandler.permanently_delete_marked_trash()
    assert RoleAssignment.objects.count() == 0
    assert WorkspaceScopedInvitation.objects.count() == 0
    assert not WorkspaceInvitationLink.objects.exists()


@pytest.mark.django_db
def test_leaving_the_workspace_removes_the_roles_of_the_member(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    assign(ws, s["viewer"], "EDITOR", s["table"])
    CoreHandler().delete_workspace_user(
        s["admin"], ws.workspaceuser_set.get(user=s["viewer"])
    )
    assert not RoleAssignment.objects.exists()
