from typing import Any

from django.contrib.auth import get_user_model
from django.db import transaction
from django.db.models import Q

from drf_spectacular.utils import extend_schema
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.decorators import (
    map_exceptions,
    validate_body,
    validate_query_parameters,
)
from baserow.api.exceptions import RequestBodyValidationException
from baserow.api.pagination import PageNumberPagination
from baserow.api.schemas import CLIENT_SESSION_ID_SCHEMA_PARAMETER, get_error_schema
from baserow.contrib.agent.api.views import AGENT_EXCEPTIONS, AGENT_ID_PATH_PARAMETER
from baserow.contrib.agent.operations import ReadAgentConfigurationOperationType
from baserow.contrib.agent.service import AgentService
from baserow.core.action.registries import action_type_registry
from baserow.core.models import WorkspaceUser
from baserow.core.operations import UpdateApplicationOperationType

from ..actions import UpdateAgentParticipationRuleActionType
from ..exceptions import (
    AgentParticipationInvalid,
    AgentRuleLeavesNoApprover,
    UnknownAgentCapability,
)
from ..participation import AgentParticipationService
from .errors import ERROR_AGENT_RULE_LEAVES_NO_APPROVER
from .participation_serializers import (
    SUBJECT_TYPE,
    ParticipationOptionsQuerySerializer,
    ParticipationRuleSerializer,
    ParticipationSerializer,
    ParticipationSubjectResponseSerializer,
    UpdateParticipationRuleSerializer,
    serialize_participation,
    serialize_subjects,
)

User = get_user_model()
TAG = "Agent applications"
PARTICIPATION_EXCEPTIONS = {
    **AGENT_EXCEPTIONS,
    AgentRuleLeavesNoApprover: ERROR_AGENT_RULE_LEAVES_NO_APPROVER,
}
READ_ERRORS = {
    401: get_error_schema(["ERROR_PERMISSION_DENIED"]),
    404: get_error_schema(["ERROR_APPLICATION_DOES_NOT_EXIST"]),
}


def _raise_validation(field: str, message: str) -> None:
    raise RequestBodyValidationException(
        {field: [{"error": message, "code": "invalid"}]}
    )


class AgentParticipationView(APIView):
    @extend_schema(
        parameters=[AGENT_ID_PATH_PARAMETER],
        tags=[TAG],
        operation_id="get_agent_participation",
        description=(
            "Who may chat with the agent, approve its held tool calls and continue "
            "the conversations its triggers started. Requires permission to read "
            "the agent's configuration."
        ),
        responses={200: ParticipationSerializer, **READ_ERRORS},
    )
    @map_exceptions(PARTICIPATION_EXCEPTIONS)
    def get(self, request: Request, agent_id: int) -> Response:
        described = AgentParticipationService().get_rules(request.user, agent_id)
        return Response(serialize_participation(described))


class AgentParticipationRuleView(APIView):
    @extend_schema(
        parameters=[AGENT_ID_PATH_PARAMETER, CLIENT_SESSION_ID_SCHEMA_PARAMETER],
        tags=[TAG],
        operation_id="update_agent_participation_rule",
        description=(
            "Sets who may do one of `chat`, `approve` and `continue`. Saving the "
            "default role removes the rule. Requires permission to update the "
            "agent and read its configuration."
        ),
        request=UpdateParticipationRuleSerializer,
        responses={
            200: ParticipationRuleSerializer,
            400: get_error_schema(
                ["ERROR_REQUEST_BODY_VALIDATION", "ERROR_AGENT_RULE_LEAVES_NO_APPROVER"]
            ),
            **READ_ERRORS,
        },
    )
    @transaction.atomic
    @map_exceptions(PARTICIPATION_EXCEPTIONS)
    @validate_body(UpdateParticipationRuleSerializer, return_validated=True)
    def put(
        self, request: Request, agent_id: int, capability: str, data: dict[str, Any]
    ) -> Response:
        service = AgentParticipationService()
        try:
            service.handler.validate_capability(capability)
        except UnknownAgentCapability:
            _raise_validation("capability", "Unknown permission.")
        ids = [subject["subject_id"] for subject in data["subjects"]]
        users = list(User.objects.filter(id__in=ids).order_by("first_name", "id"))
        if len(users) != len(set(ids)):
            _raise_validation("subjects", "Choose people in this workspace.")
        try:
            action_type_registry.get_by_type(UpdateAgentParticipationRuleActionType).do(
                request.user, agent_id, capability, data["role"], users
            )
        except AgentParticipationInvalid as error:
            _raise_validation(error.field, error.message)
        described = service.get_rules(request.user, agent_id)
        return Response(serialize_participation(described)[capability])


class AgentParticipationOptionsView(APIView):
    @extend_schema(
        parameters=[AGENT_ID_PATH_PARAMETER, ParticipationOptionsQuerySerializer],
        tags=[TAG],
        operation_id="list_agent_participation_options",
        description=(
            "The people a custom rule can name: the members of the agent's "
            "workspace, by name. Requires permission to update the agent."
        ),
        responses={200: ParticipationSubjectResponseSerializer(many=True)},
    )
    @map_exceptions(PARTICIPATION_EXCEPTIONS)
    @validate_query_parameters(
        ParticipationOptionsQuerySerializer, return_validated=True
    )
    def get(self, request: Request, agent_id: int, query_params: dict) -> Response:
        agent = AgentService().get_authorized_agent(
            request.user,
            agent_id,
            UpdateApplicationOperationType.type,
            ReadAgentConfigurationOperationType.type,
        )
        members = User.objects.filter(
            id__in=WorkspaceUser.objects.filter(workspace_id=agent.workspace_id).values(
                "user_id"
            )
        )
        if query_params["search"]:
            members = members.filter(
                Q(first_name__icontains=query_params["search"])
                | Q(email__icontains=query_params["search"])
            )
        if query_params["exclude_user_ids"]:
            members = members.exclude(id__in=query_params["exclude_user_ids"])
        paginator = PageNumberPagination(limit_page_size=100)
        page = paginator.paginate_queryset(
            members.order_by("first_name", "id"), request, self
        )
        return paginator.get_paginated_response(serialize_subjects(page))


__all__ = ["SUBJECT_TYPE"]
