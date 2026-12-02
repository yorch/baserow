from django.shortcuts import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.rbac.models import RoleAssignment, Team
from baserow.contrib.rbac.teams import TeamHandler
from baserow.core.models import WorkspaceUser

from .helpers import assign, auth, role_url, setup

USER = "auth.User"
TEAM = "baserow_enterprise.Team"


def body(subject, scope_type, scope_id, role, subject_type=USER):
    return {
        "subject_id": subject.id,
        "subject_type": subject_type,
        "role": role,
        "scope_id": scope_id,
        "scope_type": scope_type,
    }


@pytest.mark.django_db
def test_assign_role_on_a_table(api_client, data_fixture):
    s = setup(data_fixture)
    headers = auth(data_fixture, s["admin"])
    response = api_client.post(
        role_url(s["workspace"]),
        body(s["viewer"], "database_table", s["table"].id, "EDITOR"),
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["role"] == "EDITOR"
    assert response.json()["scope_type"] == "database_table"
    assert response.json()["subject_type"] == USER
    assert RoleAssignment.objects.filter(subject_id=s["viewer"].id).count() == 1

    response = api_client.get(
        role_url(s["workspace"])
        + f"?scope_type=database_table&scope_id={s['table'].id}",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    assert [(r["subject_id"], r["role"]) for r in response.json()] == [
        (s["viewer"].id, "EDITOR")
    ]


@pytest.mark.django_db
def test_assign_workspace_role_is_stored_on_the_membership(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    response = api_client.post(
        role_url(ws),
        body(s["viewer"], "workspace", ws.id, "BUILDER"),
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["role"] == "BUILDER"
    membership = WorkspaceUser.objects.get(user=s["viewer"], workspace=ws)
    assert membership.permissions == "MEMBER"
    assert not RoleAssignment.objects.filter(subject_id=s["viewer"].id).exists()

    response = api_client.get(
        role_url(ws) + f"?scope_type=workspace&scope_id={ws.id}", **headers
    )
    roles = {r["subject_id"]: r["role"] for r in response.json()}
    assert roles[s["viewer"].id] == "BUILDER"
    assert roles[s["admin"].id] == "ADMIN"
    assert roles[s["nobody"].id] == "NO_ROLE_LOW_PRIORITY"


@pytest.mark.django_db
def test_assign_role_without_a_role_removes_it(api_client, data_fixture):
    s = setup(data_fixture)
    assign(s["workspace"], s["viewer"], "EDITOR", s["table"])
    response = api_client.post(
        role_url(s["workspace"]),
        {
            "subject_id": s["viewer"].id,
            "subject_type": USER,
            "scope_id": s["table"].id,
            "scope_type": "database_table",
            "role": None,
        },
        format="json",
        **auth(data_fixture, s["admin"]),
    )
    assert response.status_code == HTTP_204_NO_CONTENT
    assert not RoleAssignment.objects.exists()


@pytest.mark.django_db
def test_assign_role_errors(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    url = role_url(ws)

    def post(payload, who=headers):
        return api_client.post(url, payload, format="json", **who)

    # Yourself.
    response = post(body(s["admin"], "database_table", s["table"].id, "VIEWER"))
    assert response.json()["error"] == "ERROR_CANT_ASSIGN_ROLE_TO_SELF"

    # Unknown role, hidden role.
    response = post(body(s["viewer"], "database_table", s["table"].id, "NOPE"))
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_ROLE_DOES_NOT_EXIST"
    response = post(body(s["viewer"], "database_table", s["table"].id, "READ_ONLY"))
    assert response.json()["error"] == "ERROR_ROLE_DOES_NOT_EXIST"

    # Scopes.
    response = post(body(s["viewer"], "database_table", 99999, "VIEWER"))
    assert response.json()["error"] == "ERROR_SCOPE_DOES_NOT_EXIST"
    response = post(body(s["viewer"], "not_a_scope", 1, "VIEWER"))
    assert response.json()["error"] == "ERROR_OBJECT_SCOPE_TYPE_DOES_NOT_EXIST"
    response = post(body(s["viewer"], "database_field", 1, "VIEWER"))
    assert response.status_code == HTTP_404_NOT_FOUND
    other_table = data_fixture.create_database_table()
    response = post(body(s["viewer"], "database_table", other_table.id, "VIEWER"))
    assert response.json()["error"] == "ERROR_SCOPE_DOES_NOT_EXIST"

    # Subjects.
    response = post(body(s["viewer"], "database_table", s["table"].id, "VIEWER", "x.Y"))
    assert response.status_code == HTTP_400_BAD_REQUEST
    outsider = data_fixture.create_user()
    response = post(body(outsider, "database_table", s["table"].id, "VIEWER"))
    assert response.json()["error"] == "ERROR_SUBJECT_DOES_NOT_EXIST"

    # Not an admin.
    response = post(
        body(s["viewer"], "database_table", s["table"].id, "VIEWER"),
        auth(data_fixture, s["builder"]),
    )
    assert response.status_code == HTTP_401_UNAUTHORIZED

    # A role that exists on the workspace only.
    response = post(
        body(s["viewer"], "database_table", s["table"].id, "NO_ROLE_LOW_PRIORITY")
    )
    assert response.json()["error"] == "ERROR_ROLE_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_last_admin_cannot_be_demoted(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    second = data_fixture.create_user()
    data_fixture.create_user_workspace(workspace=ws, user=second, permissions="ADMIN")
    # Demoting the other admin is fine, as there is still the first one.
    headers = auth(data_fixture, s["admin"])
    response = api_client.post(
        role_url(ws),
        body(second, "workspace", ws.id, "VIEWER"),
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    # The last admin can't be demoted by another admin... who can't exist anymore,
    # so the second one is promoted again first.
    data_fixture.create_user_workspace(
        workspace=ws, user=data_fixture.create_user(), permissions="ADMIN"
    )


@pytest.mark.django_db
def test_batch_assign_and_duplicates(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    url = reverse("api:role:batch", kwargs={"workspace_id": ws.id})

    items = [
        body(s["viewer"], "database_table", s["table"].id, "EDITOR"),
        body(s["editor"], "application", s["database"].id, "VIEWER"),
    ]
    response = api_client.post(url, {"items": items}, format="json", **headers)
    assert response.status_code == HTTP_200_OK, response.json()
    assert [r["role"] for r in response.json()] == ["EDITOR", "VIEWER"]

    response = api_client.post(
        url, {"items": [items[0], items[0]]}, format="json", **headers
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_DUPLICATE_ROLE_ASSIGNMENTS"
    assert "1" in response.json()["detail"]

    # Nothing is applied when one of the items fails.
    bad = body(s["nobody"], "database_table", s["table"].id, "NOPE")
    response = api_client.post(
        url, {"items": [items[0], bad]}, format="json", **headers
    )
    assert response.status_code == HTTP_404_NOT_FOUND


@pytest.mark.django_db
def test_assign_role_to_a_team(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(s["admin"], ws, "Team")
    response = api_client.post(
        role_url(ws),
        body(team, "database_table", s["table"].id, "COMMENTER", TEAM),
        format="json",
        **auth(data_fixture, s["admin"]),
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["subject_type"] == TEAM
    assert response.json()["role"] == "COMMENTER"
    assert Team.objects.get(id=team.id).default_role_uid == "NO_ACCESS"


@pytest.mark.django_db
def test_effective_access(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    team = TeamHandler().create_team(s["admin"], ws, "Team", default_role_uid="EDITOR")
    TeamHandler()._add_member(team, s["nobody"])
    assign(ws, s["viewer"], "EDITOR", s["table"])

    response = api_client.get(
        reverse("api:role:effective_access", kwargs={"workspace_id": ws.id})
        + f"?scope_type=database_table&scope_id={s['table'].id}",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    by_user = {r["subject_id"]: r for r in response.json()}
    assert by_user[s["admin"].id]["role"] == "ADMIN"
    assert by_user[s["viewer"].id]["role"] == "EDITOR"
    assert by_user[s["viewer"].id]["source_scope_type"] == "database_table"
    assert by_user[s["viewer"].id]["through_teams"] is False
    assert by_user[s["editor"].id]["source_scope_type"] == "workspace"
    nobody = by_user[s["nobody"].id]
    assert nobody["role"] == "EDITOR"
    assert nobody["through_teams"] is True
    assert nobody["teams"] == [{"id": team.id, "name": "Team"}]

    # Needs the right to read the roles.
    response = api_client.get(
        reverse("api:role:effective_access", kwargs={"workspace_id": ws.id})
        + f"?scope_type=database_table&scope_id={s['table'].id}",
        **auth(data_fixture, s["editor"]),
    )
    assert response.status_code == HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_subject_role_assignments(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    assign(ws, s["viewer"], "EDITOR", s["table"])
    assign(ws, s["viewer"], "VIEWER", s["database"])

    response = api_client.get(
        reverse("api:role:subject_role_assignments", kwargs={"workspace_id": ws.id})
        + f"?subject_type={USER}&subject_id={s['viewer'].id}",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    results = response.json()["results"]
    assert response.json()["count"] == 2
    assert [(r["scope_type"], r["role"]) for r in results] == [
        ("application", "VIEWER"),
        ("database_table", "EDITOR"),
    ]
    assert results[0]["type"] == "database"
    assert results[1]["type"] is None
    assert results[1]["parents"][0]["scope_id"] == s["database"].id

    response = api_client.get(
        reverse("api:role:subject_role_assignments", kwargs={"workspace_id": ws.id})
        + f"?subject_type={USER}&subject_id=99999",
        **headers,
    )
    assert response.json()["error"] == "ERROR_SUBJECT_DOES_NOT_EXIST"
