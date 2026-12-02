from django.shortcuts import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.rbac.models import RoleAssignment, Team, TeamSubject
from baserow.contrib.rbac.teams import SubjectReference, TeamHandler
from baserow.core.trash.handler import TrashHandler

from .helpers import assign, auth, setup


def teams_url(workspace):
    return reverse("api:teams:workspace_teams", kwargs={"workspace_id": workspace.id})


def team_url(team, name="item", **kwargs):
    return reverse(f"api:teams:{name}", kwargs={"team_id": team.id, **kwargs})


@pytest.mark.django_db
def test_create_team_with_members_and_role(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    response = api_client.post(
        teams_url(ws),
        {
            "name": "Support",
            "default_role": "VIEWER",
            "subjects": [
                {"subject_type": "auth.User", "subject_id": s["viewer"].id},
                {"subject_type": "auth.User", "subject_user_email": s["editor"].email},
            ],
        },
        format="json",
        **auth(data_fixture, s["admin"]),
    )
    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    assert body["name"] == "Support"
    assert body["default_role"] == "VIEWER"
    assert body["subject_count"] == 2
    assert {x["subject_id"] for x in body["subject_sample"]} == {
        s["viewer"].id,
        s["editor"].id,
    }
    assert body["workspace"] == ws.id


@pytest.mark.django_db
def test_create_team_default_role_rules(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])

    response = api_client.post(teams_url(ws), {"name": "A"}, format="json", **headers)
    assert response.json()["default_role"] == "NO_ACCESS"

    response = api_client.post(
        teams_url(ws), {"name": "B", "default_role": None}, format="json", **headers
    )
    assert response.json()["default_role"] is None

    response = api_client.post(
        teams_url(ws), {"name": "C", "default_role": "NOPE"}, format="json", **headers
    )
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_ROLE_DOES_NOT_EXIST"

    response = api_client.post(
        teams_url(ws),
        {"name": "D", "default_role": "NO_ROLE_LOW_PRIORITY"},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_404_NOT_FOUND

    # Unknown fields are rejected.
    response = api_client.post(
        teams_url(ws), {"name": "E", "unknown": 1}, format="json", **headers
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"


@pytest.mark.django_db
def test_team_name_must_be_unique_and_permissions(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    api_client.post(teams_url(ws), {"name": "Same"}, format="json", **headers)
    response = api_client.post(
        teams_url(ws), {"name": "Same"}, format="json", **headers
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_TEAM_NAME_NOT_UNIQUE"

    response = api_client.post(
        teams_url(ws),
        {"name": "Other"},
        format="json",
        **auth(data_fixture, s["builder"]),
    )
    assert response.status_code == HTTP_401_UNAUTHORIZED


@pytest.mark.django_db
def test_create_team_subject_errors(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    outsider = data_fixture.create_user()

    def create(subjects):
        return api_client.post(
            teams_url(ws),
            {"name": f"T{len(str(subjects))}{id(subjects)}", "subjects": subjects},
            format="json",
            **headers,
        )

    assert (
        create([{"subject_type": "auth.User", "subject_id": outsider.id}]).json()[
            "error"
        ]
        == "ERROR_SUBJECT_NOT_IN_GROUP"
    )
    assert (
        create([{"subject_type": "auth.User", "subject_id": 99999}]).json()["error"]
        == "ERROR_SUBJECT_DOES_NOT_EXIST"
    )
    assert (
        create([{"subject_type": "auth.User"}]).json()["error"]
        == "ERROR_SUBJECT_BAD_REQUEST"
    )
    assert Team.objects.count() == 0


@pytest.mark.django_db
def test_list_teams_search_sort_and_counts(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    handler = TeamHandler()
    big = handler.create_team(
        s["admin"],
        ws,
        "Big",
        subjects=[
            SubjectReference(subject_id=s["viewer"].id),
            SubjectReference(subject_id=s["editor"].id),
        ],
    )
    handler.create_team(s["admin"], ws, "Alpha")
    assign(ws, big, "EDITOR", s["table"])
    headers = auth(data_fixture, s["admin"])

    response = api_client.get(teams_url(ws), **headers)
    assert response.status_code == HTTP_200_OK
    assert [t["name"] for t in response.json()] == ["Alpha", "Big"]
    big_row = response.json()[1]
    assert big_row["subject_count"] == 2
    assert big_row["role_assignment_count"] == 1

    response = api_client.get(teams_url(ws) + "?sorts=-subjects", **headers)
    assert [t["name"] for t in response.json()] == ["Big", "Alpha"]
    response = api_client.get(teams_url(ws) + "?search=alp", **headers)
    assert [t["name"] for t in response.json()] == ["Alpha"]


@pytest.mark.django_db
def test_update_team_semantics(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    team = TeamHandler().create_team(
        s["admin"],
        ws,
        "Team",
        default_role_uid="EDITOR",
        subjects=[SubjectReference(subject_id=s["viewer"].id)],
    )

    # Without subjects the members stay, without default_role it resets.
    response = api_client.put(
        team_url(team), {"name": "Renamed"}, format="json", **headers
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["name"] == "Renamed"
    assert response.json()["default_role"] == "NO_ACCESS"
    assert response.json()["subject_count"] == 1

    # With subjects the members are replaced.
    response = api_client.put(
        team_url(team),
        {
            "name": "Renamed",
            "default_role": None,
            "subjects": [{"subject_type": "auth.User", "subject_id": s["editor"].id}],
        },
        format="json",
        **headers,
    )
    assert response.json()["default_role"] is None
    assert [x["subject_id"] for x in response.json()["subject_sample"]] == [
        s["editor"].id
    ]
    assert not RoleAssignment.objects.filter(subject_id=team.id).exists()

    response = api_client.get(team_url(team), **headers)
    assert response.json()["name"] == "Renamed"
    other = TeamHandler().create_team(s["admin"], ws, "Other")
    response = api_client.put(
        team_url(other), {"name": "Renamed"}, format="json", **headers
    )
    assert response.json()["error"] == "ERROR_TEAM_NAME_NOT_UNIQUE"
    response = api_client.get(
        reverse("api:teams:item", kwargs={"team_id": 99999}), **headers
    )
    assert response.json()["error"] == "ERROR_TEAM_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_delete_team_trashes_and_restores(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    team = TeamHandler().create_team(
        s["admin"], ws, "Team", subjects=[SubjectReference(subject_id=s["viewer"].id)]
    )
    response = api_client.delete(team_url(team), **headers)
    assert response.status_code == HTTP_204_NO_CONTENT
    assert Team.objects.count() == 0
    assert Team.trash.count() == 1

    response = api_client.delete(team_url(team), **headers)
    assert response.status_code == HTTP_404_NOT_FOUND

    team = Team.trash.get()
    from baserow.core.trash.handler import TrashHandler

    TrashHandler.restore_item(s["admin"], "team", team.id)
    assert Team.objects.count() == 1
    assert TeamSubject.objects.count() == 1


@pytest.mark.django_db
def test_permanently_deleting_a_team_removes_its_data(data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(
        s["admin"],
        ws,
        "Team",
        subjects=[SubjectReference(subject_id=s["viewer"].id)],
        default_role_uid="EDITOR",
    )
    assign(ws, team, "VIEWER", s["table"])
    link = TeamHandler().create_team_invitation_link(s["admin"], team, "link")
    TeamHandler().delete_team(s["admin"], team)

    TrashHandler.permanently_delete(Team.trash.get())
    assert Team.objects_and_trash.count() == 0
    assert TeamSubject.objects_and_trash.count() == 0
    assert RoleAssignment.objects.count() == 0
    from baserow.core.models import WorkspaceInvitationLink

    assert not WorkspaceInvitationLink.objects.filter(id=link.id).exists()


@pytest.mark.django_db
def test_team_subjects_endpoints(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    team = TeamHandler().create_team(s["admin"], ws, "Team")

    response = api_client.post(
        team_url(team, "subjects"),
        {"subject_type": "auth.User", "subject_id": s["viewer"].id},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    subject_id = response.json()["id"]
    assert response.json()["subject_type"] == "auth.User"
    assert response.json()["team"] == team.id

    response = api_client.post(
        team_url(team, "subjects"),
        {"subject_user_email": s["editor"].email},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK

    response = api_client.get(team_url(team, "subjects"), **headers)
    assert len(response.json()) == 2

    response = api_client.get(
        team_url(team, "subject", subject_id=subject_id), **headers
    )
    assert response.status_code == HTTP_200_OK, response.json()

    response = api_client.delete(
        team_url(team, "subject", subject_id=subject_id), **headers
    )
    assert response.status_code == HTTP_204_NO_CONTENT
    assert TeamSubject.objects.count() == 1

    outsider = data_fixture.create_user()
    response = api_client.post(
        team_url(team, "subjects"),
        {"subject_id": outsider.id},
        format="json",
        **headers,
    )
    assert response.json()["error"] == "ERROR_SUBJECT_NOT_IN_GROUP"
    response = api_client.post(team_url(team, "subjects"), {}, format="json", **headers)
    assert response.json()["error"] == "ERROR_SUBJECT_BAD_REQUEST"
    response = api_client.post(
        team_url(team, "subjects"),
        {"subject_type": "baserow_enterprise.Team", "subject_id": team.id},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_team_invitations_and_links(api_client, data_fixture):
    s = setup(data_fixture)
    ws = s["workspace"]
    headers = auth(data_fixture, s["admin"])
    team = TeamHandler().create_team(s["admin"], ws, "Team")

    response = api_client.post(
        team_url(team, "invitations"),
        {"email": "New@Example.com"},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json()["email"] == "new@example.com"
    assert response.json()["team_id"] == team.id
    invitation_id = response.json()["id"]

    response = api_client.get(team_url(team, "invitations"), **headers)
    assert [i["email"] for i in response.json()] == ["new@example.com"]

    response = api_client.post(
        team_url(team, "invitations"),
        {"email": s["viewer"].email},
        format="json",
        **headers,
    )
    assert response.json()["error"] == "ERROR_GROUP_USER_ALREADY_EXISTS"

    response = api_client.delete(
        team_url(team, "invitation", team_invitation_id=invitation_id), **headers
    )
    assert response.status_code == HTTP_204_NO_CONTENT
    response = api_client.delete(
        team_url(team, "invitation", team_invitation_id=invitation_id), **headers
    )
    assert response.json()["error"] == "ERROR_TEAM_INVITATION_DOES_NOT_EXIST"

    response = api_client.post(
        team_url(team, "invitation_links"), {"name": "Link"}, format="json", **headers
    )
    assert response.status_code == HTTP_200_OK, response.json()
    link_id = response.json()["id"]
    assert response.json()["team_id"] == team.id
    response = api_client.get(team_url(team, "invitation_links"), **headers)
    assert [i["id"] for i in response.json()] == [link_id]

    response = api_client.patch(
        team_url(team, "invitation_link", invitation_link_id=link_id),
        {},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    response = api_client.patch(
        team_url(team, "invitation_link", invitation_link_id=link_id),
        {"name": "New", "password": "a-long-password"},
        format="json",
        **headers,
    )
    assert response.json()["name"] == "New"
    assert response.json()["has_password"] is True
    response = api_client.delete(
        team_url(team, "invitation_link", invitation_link_id=link_id), **headers
    )
    assert response.status_code == HTTP_204_NO_CONTENT


@pytest.mark.django_db
def test_accepting_a_team_invitation_adds_the_member(data_fixture):
    from baserow.core.handler import CoreHandler

    s = setup(data_fixture)
    ws = s["workspace"]
    team = TeamHandler().create_team(s["admin"], ws, "Team", default_role_uid="EDITOR")
    team_invitation = TeamHandler().create_team_invitation(
        s["admin"], team, "newbie@example.com"
    )
    assert team_invitation.invitation.permissions == "NO_ROLE_LOW_PRIORITY"

    newbie = data_fixture.create_user(email="newbie@example.com")
    CoreHandler().accept_workspace_invitation(newbie, team_invitation.invitation)
    assert TeamSubject.objects.filter(team=team, subject_id=newbie.id).exists()


@pytest.mark.django_db
def test_team_role_actions_are_registered_but_not_undoable():
    from baserow.contrib.rbac.actions import ROLE_ACTION_TYPES, TEAM_ACTION_TYPES
    from baserow.core.action.registries import action_type_registry

    for action_type in [*ROLE_ACTION_TYPES, *TEAM_ACTION_TYPES]:
        registered = action_type_registry.get(action_type.type)
        assert not hasattr(registered, "undo")
