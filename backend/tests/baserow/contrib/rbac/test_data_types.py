from django.shortcuts import reverse

import pytest

from baserow.contrib.rbac.roles import role_cache
from baserow.contrib.rbac.scoped import ScopedInvitationHandler
from baserow.contrib.rbac.teams import SubjectReference, TeamHandler
from baserow.core.handler import CoreHandler

from .helpers import assign, auth, setup


def members(api_client, data_fixture, s, who="admin"):
    response = api_client.get(
        reverse(
            "api:workspaces:users:list", kwargs={"workspace_id": s["workspace"].id}
        ),
        **auth(data_fixture, s[who]),
    )
    assert response.status_code == 200, response.json()
    return {row["user_id"]: row for row in response.json()}


@pytest.mark.django_db
def test_member_data_types(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(
        s["admin"],
        ws,
        "Team",
        default_role_uid="EDITOR",
        subjects=[
            SubjectReference(subject_id=s["nobody"].id),
            SubjectReference(subject_id=s["viewer"].id),
        ],
    )
    assign(ws, s["viewer"], "EDITOR", s["table"])
    assign(ws, s["viewer"], "COMMENTER", s["database"])

    rows = members(api_client, data_fixture, s)
    assert rows[s["viewer"].id]["teams"] == [{"id": team.id, "name": "Team"}]
    assert rows[s["admin"].id]["teams"] == []
    assert rows[s["admin"].id]["highest_role_uid"] == "ADMIN"
    assert rows[s["viewer"].id]["highest_role_uid"] == "EDITOR"
    assert rows[s["viewer"].id]["role_assignment_count"] == 2
    assert rows[s["admin"].id]["role_assignment_count"] == 0

    # Only the members without a role of their own have a team workspace role.
    assert rows[s["viewer"].id]["team_workspace_role"] is None
    assert rows[s["nobody"].id]["team_workspace_role"] == {
        "role_uid": "EDITOR",
        "teams": [{"id": team.id, "name": "Team"}],
    }
    assert rows[s["nobody"].id]["highest_role_uid"] == "EDITOR"


@pytest.mark.django_db
def test_member_data_depends_on_what_the_requester_may_read(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(
        s["admin"],
        ws,
        "Team",
        default_role_uid="EDITOR",
        subjects=[SubjectReference(subject_id=s["nobody"].id)],
    )

    # Viewers may not list the members at all.
    response = api_client.get(
        reverse("api:workspaces:users:list", kwargs={"workspace_id": ws.id}),
        **auth(data_fixture, s["viewer"]),
    )
    assert response.status_code == 401

    # Editors do, but only admins read how teams give members a role.
    rows = members(api_client, data_fixture, s, "editor")
    assert rows[s["nobody"].id]["teams"] == [{"id": team.id, "name": "Team"}]
    assert rows[s["nobody"].id]["highest_role_uid"] == "EDITOR"
    assert rows[s["nobody"].id]["team_workspace_role"] is None


@pytest.mark.django_db
def test_trashed_teams_are_not_listed_for_members(api_client, data_fixture):
    s = setup(data_fixture)
    team = TeamHandler().create_team(
        s["admin"],
        s["workspace"],
        "Gone",
        subjects=[SubjectReference(subject_id=s["viewer"].id)],
    )
    TeamHandler().delete_team(s["admin"], team)
    rows = members(api_client, data_fixture, s)
    assert rows[s["viewer"].id]["teams"] == []


@pytest.mark.django_db
def test_invitation_data_types(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(s["admin"], ws, "Team")
    TeamHandler().create_team_invitation(s["admin"], team, "one@example.com")
    ScopedInvitationHandler().create_scoped_invitation(
        s["admin"], ws, "one@example.com", role_cache.by_uid("EDITOR"), s["table"]
    )
    CoreHandler().create_workspace_invitation(
        s["admin"], ws, "two@example.com", "VIEWER"
    )

    response = api_client.get(
        reverse("api:workspaces:invitations:list", kwargs={"workspace_id": ws.id}),
        **auth(data_fixture, s["admin"]),
    )
    assert response.status_code == 200, response.json()
    by_email = {row["email"]: row for row in response.json()}
    assert by_email["one@example.com"]["teams"] == [{"id": team.id, "name": "Team"}]
    assert by_email["one@example.com"]["scopes"] == [
        {
            "scope_type": "database_table",
            "scope_id": s["table"].id,
            "name": s["table"].name,
            "role": "EDITOR",
        }
    ]
    assert by_email["two@example.com"]["teams"] == []
    assert by_email["two@example.com"]["scopes"] == []


@pytest.mark.django_db
def test_workspace_roles_are_accepted_for_members_and_invitations(
    api_client, data_fixture
):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    for uid, stored in (("COMMENTER", "COMMENTER"), ("BUILDER", "MEMBER")):
        response = api_client.post(
            reverse("api:workspaces:invitations:list", kwargs={"workspace_id": ws.id}),
            {"email": f"{uid.lower()}@example.com", "permissions": uid},
            format="json",
            **headers,
        )
        assert response.status_code == 200, response.json()
    response = api_client.post(
        reverse("api:workspaces:invitations:list", kwargs={"workspace_id": ws.id}),
        {"email": "bad@example.com", "permissions": "READ_ONLY"},
        format="json",
        **headers,
    )
    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_INVALID_WORKSPACE_ROLE"
