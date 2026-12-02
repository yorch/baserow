import json
from uuid import UUID

from django.db import DEFAULT_DB_ALIAS

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.status import HTTP_201_CREATED, HTTP_204_NO_CONTENT
from rest_framework.views import APIView

from baserow.api.chat_runs.errors import (
    ERROR_CHAT_RUN_IN_PROGRESS,
    ERROR_CHAT_RUN_LIMIT,
)
from baserow.api.decorators import map_exceptions, validate_body
from baserow.api.errors import ERROR_GROUP_DOES_NOT_EXIST, ERROR_USER_NOT_IN_GROUP
from baserow.api.pagination import LimitOffsetPagination
from baserow.api.schemas import get_error_schema
from baserow.api.sessions import (
    get_untrusted_client_session_id,
    set_untrusted_client_session_id_from_request_or_raise_if_invalid,
)
from baserow.config.db_routers import set_db_alias
from baserow.contrib.assistant.constants import CHAT_LIST_PAGE_SIZE
from baserow.contrib.assistant.exceptions import (
    AssistantChatDoesNotExist,
    AssistantChatMessagePredictionDoesNotExist,
    AssistantConfiguredModelNotAvailableError,
    AssistantModelDisabledError,
    AssistantModelNotSupportedError,
)
from baserow.contrib.assistant.handler import AssistantHandler
from baserow.contrib.assistant.messages import serialize_message
from baserow.contrib.assistant.service import AssistantService
from baserow.core.chat_runs.exceptions import ChatRunAlreadyActive, ChatRunLimitReached
from baserow.core.exceptions import UserNotInWorkspace, WorkspaceDoesNotExist

from .errors import (
    ERROR_ASSISTANT_CHAT_DOES_NOT_EXIST,
    ERROR_ASSISTANT_CONFIGURED_MODEL_NOT_AVAILABLE,
    ERROR_ASSISTANT_MODEL_DISABLED,
    ERROR_ASSISTANT_MODEL_NOT_SUPPORTED,
    ERROR_CANNOT_SUBMIT_MESSAGE_FEEDBACK,
)
from .serializers import (
    AssistantChatSerializer,
    ChatMessagesSerializer,
    FeedbackSerializer,
    SendMessageResponseSerializer,
    SendMessageSerializer,
)

TAG = "AI Assistant"

# Subclasses first: the exceptions are matched in this order.
EXCEPTIONS = {
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    WorkspaceDoesNotExist: ERROR_GROUP_DOES_NOT_EXIST,
    AssistantChatDoesNotExist: ERROR_ASSISTANT_CHAT_DOES_NOT_EXIST,
    AssistantModelDisabledError: ERROR_ASSISTANT_MODEL_DISABLED,
    AssistantConfiguredModelNotAvailableError: ERROR_ASSISTANT_CONFIGURED_MODEL_NOT_AVAILABLE,
    AssistantModelNotSupportedError: ERROR_ASSISTANT_MODEL_NOT_SUPPORTED,
    AssistantChatMessagePredictionDoesNotExist: ERROR_CANNOT_SUBMIT_MESSAGE_FEEDBACK,
    ChatRunAlreadyActive: ERROR_CHAT_RUN_IN_PROGRESS,
    ChatRunLimitReached: ERROR_CHAT_RUN_LIMIT,
}

CHAT_UUID_PARAMETER = OpenApiParameter(
    name="chat_uuid",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.UUID,
    description="The uuid of the chat, chosen by the client.",
)


class AssistantChatsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        tags=[TAG],
        operation_id="list_assistant_chats",
        description="Lists the authenticated user's chats with the assistant in "
        "a workspace, the most recently used first.",
        parameters=[
            OpenApiParameter(
                "workspace_id",
                OpenApiTypes.INT,
                required=True,
                description="The workspace to list the chats of.",
            )
        ],
        responses={
            200: AssistantChatSerializer(many=True),
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(["ERROR_GROUP_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request) -> Response:
        set_db_alias(DEFAULT_DB_ALIAS)
        try:
            workspace_id = int(request.query_params.get("workspace_id", ""))
        except ValueError:
            raise WorkspaceDoesNotExist()
        chats = AssistantService().list_chats(request.user, workspace_id)
        paginator = LimitOffsetPagination(limit_page_size=CHAT_LIST_PAGE_SIZE)
        page = paginator.paginate_queryset(chats, request, self)
        return paginator.get_paginated_response(
            AssistantChatSerializer(page, many=True).data
        )


class AssistantChatMessagesView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        tags=[TAG],
        operation_id="get_assistant_chat_messages",
        description="Reads a chat: its latest messages, and its active and "
        "latest runs, consistent with each other.",
        parameters=[CHAT_UUID_PARAMETER],
        responses={
            200: ChatMessagesSerializer,
            404: get_error_schema(["ERROR_ASSISTANT_CHAT_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, chat_uuid: UUID) -> Response:
        set_db_alias(DEFAULT_DB_ALIAS)
        return Response(AssistantService().get_snapshot(request.user, chat_uuid))

    @extend_schema(
        tags=[TAG],
        operation_id="send_assistant_chat_message",
        description="Saves a message, creating the chat when its uuid is new, "
        "and starts the run that answers it. Follow the run with "
        "`/api/chat-runs/{run_id}/stream/`.",
        parameters=[CHAT_UUID_PARAMETER],
        request=SendMessageSerializer,
        responses={
            201: SendMessageResponseSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_ASSISTANT_MODEL_DISABLED",
                    "ERROR_ASSISTANT_MODEL_NOT_SUPPORTED",
                    "ERROR_ASSISTANT_CONFIGURED_MODEL_NOT_AVAILABLE",
                ]
            ),
            404: get_error_schema(["ERROR_ASSISTANT_CHAT_DOES_NOT_EXIST"]),
            409: get_error_schema(["ERROR_CHAT_RUN_IN_PROGRESS"]),
            429: get_error_schema(["ERROR_CHAT_RUN_LIMIT"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    @validate_body(SendMessageSerializer, return_validated=True)
    def post(self, request: Request, data: dict, chat_uuid: UUID) -> Response:
        set_db_alias(DEFAULT_DB_ALIAS)
        set_untrusted_client_session_id_from_request_or_raise_if_invalid(
            request.user, request
        )
        run, message = AssistantService().send_message(
            request.user,
            chat_uuid,
            data["content"],
            json.loads(json.dumps(data["ui_context"])),
            data["tab_id"],
            get_untrusted_client_session_id(request.user),
        )
        handler = AssistantHandler()
        return Response(
            {
                "run": handler.serialize_run(run),
                "human_message": serialize_message(message, message.chat.title),
            },
            status=HTTP_201_CREATED,
        )

    @extend_schema(
        tags=[TAG],
        operation_id="cancel_assistant_chat_run",
        description="Stops the run that is answering the chat. Nothing happens "
        "when none is.",
        parameters=[CHAT_UUID_PARAMETER],
        responses={
            204: None,
            404: get_error_schema(["ERROR_ASSISTANT_CHAT_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def delete(self, request: Request, chat_uuid: UUID) -> Response:
        set_db_alias(DEFAULT_DB_ALIAS)
        AssistantService().cancel(request.user, chat_uuid)
        return Response(status=HTTP_204_NO_CONTENT)


class AssistantMessageFeedbackView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        tags=[TAG],
        operation_id="submit_assistant_message_feedback",
        description="Rates an answer of the assistant. A null sentiment clears "
        "the rating. The text is kept only with a dislike.",
        parameters=[
            OpenApiParameter(
                "message_id",
                OpenApiTypes.INT,
                OpenApiParameter.PATH,
                description="The answer to rate.",
            )
        ],
        request=FeedbackSerializer,
        responses={
            204: None,
            400: get_error_schema(
                [
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_CANNOT_SUBMIT_MESSAGE_FEEDBACK",
                ]
            ),
            404: get_error_schema(["ERROR_ASSISTANT_CHAT_DOES_NOT_EXIST"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    @validate_body(FeedbackSerializer, return_validated=True)
    def put(self, request: Request, data: dict, message_id: int) -> Response:
        set_db_alias(DEFAULT_DB_ALIAS)
        AssistantService().set_feedback(
            request.user, message_id, data["sentiment"], data.get("feedback")
        )
        return Response(status=HTTP_204_NO_CONTENT)
