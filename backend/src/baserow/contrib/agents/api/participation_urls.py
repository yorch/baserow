from django.urls import re_path

from .participation_views import (
    AgentParticipationOptionsView,
    AgentParticipationRuleView,
    AgentParticipationView,
)

app_name = "baserow.contrib.agents.api.participation"

urlpatterns = [
    re_path(
        r"^(?P<agent_id>[0-9]+)/permissions/$",
        AgentParticipationView.as_view(),
        name="list",
    ),
    re_path(
        r"^(?P<agent_id>[0-9]+)/permissions/options/$",
        AgentParticipationOptionsView.as_view(),
        name="options",
    ),
    re_path(
        r"^(?P<agent_id>[0-9]+)/permissions/(?P<capability>[-\w]+)/$",
        AgentParticipationRuleView.as_view(),
        name="rule",
    ),
]
