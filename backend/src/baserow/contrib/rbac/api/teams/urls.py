from django.urls import re_path

from .views import (
    TeamInvitationLinksView,
    TeamInvitationLinkView,
    TeamInvitationsView,
    TeamInvitationView,
    TeamSubjectsView,
    TeamSubjectView,
    TeamView,
    WorkspaceTeamsView,
)

app_name = "baserow.contrib.rbac.api.teams"

urlpatterns = [
    re_path(
        r"workspace/(?P<workspace_id>[0-9]+)/$",
        WorkspaceTeamsView.as_view(),
        name="workspace_teams",
    ),
    re_path(r"(?P<team_id>[0-9]+)/$", TeamView.as_view(), name="item"),
    re_path(
        r"(?P<team_id>[0-9]+)/subjects/$", TeamSubjectsView.as_view(), name="subjects"
    ),
    re_path(
        r"(?P<team_id>[0-9]+)/subjects/(?P<subject_id>[0-9]+)/$",
        TeamSubjectView.as_view(),
        name="subject",
    ),
    re_path(
        r"(?P<team_id>[0-9]+)/invitations/$",
        TeamInvitationsView.as_view(),
        name="invitations",
    ),
    re_path(
        r"(?P<team_id>[0-9]+)/invitations/(?P<team_invitation_id>[0-9]+)/$",
        TeamInvitationView.as_view(),
        name="invitation",
    ),
    re_path(
        r"(?P<team_id>[0-9]+)/invitation-links/$",
        TeamInvitationLinksView.as_view(),
        name="invitation_links",
    ),
    re_path(
        r"(?P<team_id>[0-9]+)/invitation-links/(?P<invitation_link_id>[0-9]+)/$",
        TeamInvitationLinkView.as_view(),
        name="invitation_link",
    ),
]
