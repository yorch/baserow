import json
from collections.abc import AsyncIterator
from contextlib import aclosing
from typing import Any
from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.http import HttpResponse, StreamingHttpResponse
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.chat_runs.errors import (
    ERROR_CHAT_RUN_DOES_NOT_EXIST,
    ERROR_CHAT_RUN_IN_PROGRESS,
)
from baserow.api.chat_runs.serializers import ChatRunStreamQuerySerializer
from baserow.api.decorators import (
    map_exceptions,
    validate_body,
    validate_query_parameters,
)
from baserow.api.schemas import get_error_schema
from baserow.config.db_routers import set_db_alias
from baserow.contrib.agent.api.channels.errors import (
    ERROR_AGENT_CHANNEL_DOES_NOT_EXIST,
)
from baserow.contrib.agent.api.errors import (
    ERROR_AGENT_BUSY,
    ERROR_AGENT_CONVERSATION_DOES_NOT_EXIST,
    ERROR_AGENT_CONVERSATION_WAITING_FOR_APPROVAL,
    ERROR_AGENT_MESSAGE_CONFLICT,
    ERROR_AGENT_NOT_READY,
)
from baserow.contrib.agent.channels.exceptions import AgentChannelDoesNotExist
from baserow.contrib.agent.channels.visitors import AgentVisitorService
from baserow.contrib.agent.exceptions import (
    AgentConversationDoesNotExist,
    AgentConversationWaitingForApproval,
    AgentMessageConflict,
    AgentNotReady,
)
from baserow.core.chat_runs.constants import ChatRunEventKind
from baserow.core.chat_runs.exceptions import (
    ChatRunAlreadyActive,
    ChatRunDoesNotExist,
    ChatRunLimitReached,
)
from baserow.core.chat_runs.service import serialize_run
from baserow.core.chat_runs.stream import follow_run

from ..constants import WIDGET_SCRIPT_MAX_AGE
from ..models import PublicChatAgentChannel
from ..public_chat import PublicChatHandler, serialize_visitor_message
from ..widget import build_widget_script
from .errors import (
    ERROR_AGENT_PUBLIC_CHAT_UNAUTHORIZED,
    ERROR_AGENT_PUBLIC_CHAT_WRONG_PASSWORD,
)
from .exceptions import PublicChatUnauthorized, PublicChatWrongPassword
from .serializers import (
    PublicChatAuthRequestSerializer,
    PublicChatAuthResponseSerializer,
    PublicChatConversationSerializer,
    PublicChatInfoSerializer,
    PublicChatSendRequestSerializer,
    PublicChatStartedConversationSerializer,
    PublicChatStartRequestSerializer,
    PublicChatStopSerializer,
)
from .throttling import PublicChatAuthRateThrottle, PublicChatStartRateThrottle

TAG = "Agent public chat"
SLUG_PARAMETER = OpenApiParameter(
    name="slug",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.STR,
    description="The secret in the address of the public chat.",
)
TOKEN_HEADER = settings.PUBLIC_AGENT_CHAT_AUTHORIZATION_HEADER
AUTHORIZATION_META_KEY = "HTTP_" + TOKEN_HEADER.upper().replace("-", "_")
TOKEN_PARAMETER = OpenApiParameter(
    name=TOKEN_HEADER,
    location=OpenApiParameter.HEADER,
    type=OpenApiTypes.STR,
    description="`JWT <token>` from the auth or conversation endpoints.",
    required=False,
)
EXCEPTIONS = {
    AgentChannelDoesNotExist: ERROR_AGENT_CHANNEL_DOES_NOT_EXIST,
    AgentConversationDoesNotExist: ERROR_AGENT_CONVERSATION_DOES_NOT_EXIST,
    AgentNotReady: ERROR_AGENT_NOT_READY,
    AgentMessageConflict: ERROR_AGENT_MESSAGE_CONFLICT,
    AgentConversationWaitingForApproval: ERROR_AGENT_CONVERSATION_WAITING_FOR_APPROVAL,
    ChatRunAlreadyActive: ERROR_CHAT_RUN_IN_PROGRESS,
    ChatRunLimitReached: ERROR_AGENT_BUSY,
    ChatRunDoesNotExist: ERROR_CHAT_RUN_DOES_NOT_EXIST,
    PublicChatUnauthorized: ERROR_AGENT_PUBLIC_CHAT_UNAUTHORIZED,
    PublicChatWrongPassword: ERROR_AGENT_PUBLIC_CHAT_WRONG_PASSWORD,
}
NOT_FOUND = get_error_schema(["ERROR_AGENT_CHANNEL_DOES_NOT_EXIST"])
UNAUTHORIZED = get_error_schema(["ERROR_AGENT_PUBLIC_CHAT_UNAUTHORIZED"])


class PublicChatQuerySerializer(ChatRunStreamQuerySerializer):
    run_id = serializers.UUIDField(help_text="The run writing the reply to follow.")


@method_decorator(never_cache, name="dispatch")
class PublicChatBaseView(APIView):
    """What every anonymous visitor endpoint shares."""

    permission_classes = (AllowAny,)

    def get_chat(self, slug: str) -> PublicChatAgentChannel:
        return PublicChatHandler().get_chat(slug)

    def get_claims(self, request: Request, chat: PublicChatAgentChannel):
        return PublicChatHandler().read_token(
            chat, request.META.get(AUTHORIZATION_META_KEY)
        )

    def require_access(self, request: Request, chat: PublicChatAgentChannel) -> None:
        """
        :raises PublicChatUnauthorized: When the chat has a password the visitor's
            token doesn't prove they know.
        """

        handler = PublicChatHandler()
        if not handler.has_access(chat, self.get_claims(request, chat)):
            raise PublicChatUnauthorized

    def get_conversation_uuid(self, request: Request, chat: PublicChatAgentChannel):
        """
        :raises PublicChatUnauthorized: When the visitor has no conversation token
            for this chat.
        """

        uuid = PublicChatHandler().get_conversation_uuid(self.get_claims(request, chat))
        if uuid is None:
            raise PublicChatUnauthorized
        return uuid


def serialize_conversation(
    messages: list, run_id: UUID | None, **extra: Any
) -> dict[str, Any]:
    return {
        "messages": [serialize_visitor_message(message) for message in messages],
        "run_id": str(run_id) if run_id else None,
        **extra,
    }


class PublicChatView(PublicChatBaseView):
    @extend_schema(
        tags=[TAG],
        operation_id="get_agent_public_chat",
        parameters=[SLUG_PARAMETER, TOKEN_PARAMETER],
        description="What the chat page needs before the first message. Nothing "
        "but its appearance and whether it has a password is revealed until the "
        "visitor has access.",
        responses={200: PublicChatInfoSerializer, 404: NOT_FOUND},
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, slug: str) -> Response:
        chat = self.get_chat(slug)
        has_access = PublicChatHandler().has_access(
            chat, self.get_claims(request, chat)
        )
        agent = chat.agent
        return Response(
            {
                "title": (chat.title or agent.name) if has_access else "",
                "welcome_text": chat.welcome_text if has_access else "",
                "suggested_messages": (
                    list(agent.suggested_messages or []) if has_access else []
                ),
                "password_protected": chat.has_password,
                "has_access": has_access,
                "accent_color": chat.accent_color,
                "background": chat.background,
                "background_color": chat.background_color,
            }
        )


class PublicChatAuthView(PublicChatBaseView):
    throttle_classes = (
        *PublicChatBaseView.throttle_classes,
        PublicChatAuthRateThrottle,
    )

    @extend_schema(
        tags=[TAG],
        operation_id="authorize_agent_public_chat",
        parameters=[SLUG_PARAMETER],
        description="Exchanges the password of the chat for an access token.",
        request=PublicChatAuthRequestSerializer,
        responses={
            200: PublicChatAuthResponseSerializer,
            401: get_error_schema(["ERROR_AGENT_PUBLIC_CHAT_WRONG_PASSWORD"]),
            404: NOT_FOUND,
        },
    )
    @map_exceptions(EXCEPTIONS)
    @validate_body(PublicChatAuthRequestSerializer, return_validated=True)
    def post(self, request: Request, slug: str, data: dict) -> Response:
        chat = self.get_chat(slug)
        if not chat.check_password(data["password"]):
            raise PublicChatWrongPassword
        return Response({"access_token": PublicChatHandler().create_access_token(chat)})


class PublicChatConversationsView(PublicChatBaseView):
    throttle_classes = (
        *PublicChatBaseView.throttle_classes,
        PublicChatStartRateThrottle,
    )

    @extend_schema(
        tags=[TAG],
        operation_id="start_agent_public_chat_conversation",
        parameters=[SLUG_PARAMETER, TOKEN_PARAMETER],
        description="Starts a conversation with the visitor's first message. "
        "Sending the same key and message again returns the same conversation.",
        request=PublicChatStartRequestSerializer,
        responses={
            200: PublicChatStartedConversationSerializer,
            400: get_error_schema(
                ["ERROR_REQUEST_BODY_VALIDATION", "ERROR_AGENT_NOT_READY"]
            ),
            401: UNAUTHORIZED,
            404: NOT_FOUND,
            409: get_error_schema(["ERROR_AGENT_MESSAGE_CONFLICT"]),
            429: get_error_schema(["ERROR_AGENT_BUSY"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    @validate_body(PublicChatStartRequestSerializer, return_validated=True)
    def post(self, request: Request, slug: str, data: dict) -> Response:
        chat = self.get_chat(slug)
        self.require_access(request, chat)
        result = AgentVisitorService().start_conversation(
            chat, data["key"], data["content"]
        )
        token = PublicChatHandler().create_conversation_token(
            chat, result.conversation.uuid
        )
        messages = [result.message] + ([result.reply] if result.reply else [])
        return Response(serialize_conversation(messages, result.run_id, token=token))


class PublicChatConversationView(PublicChatBaseView):
    @extend_schema(
        tags=[TAG],
        operation_id="get_agent_public_chat_conversation",
        parameters=[SLUG_PARAMETER, TOKEN_PARAMETER],
        description="The latest messages of the visitor's conversation.",
        responses={
            200: PublicChatConversationSerializer,
            401: UNAUTHORIZED,
            404: get_error_schema(
                [
                    "ERROR_AGENT_CHANNEL_DOES_NOT_EXIST",
                    "ERROR_AGENT_CONVERSATION_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, slug: str) -> Response:
        chat = self.get_chat(slug)
        conversation_uuid = self.get_conversation_uuid(request, chat)
        result = AgentVisitorService().get_conversation(chat, conversation_uuid)
        return Response(serialize_conversation(result.messages, result.run_id))


class PublicChatMessagesView(PublicChatBaseView):
    @extend_schema(
        tags=[TAG],
        operation_id="send_agent_public_chat_message",
        parameters=[SLUG_PARAMETER, TOKEN_PARAMETER],
        description="Adds the next message of the visitor. Sending the same uuid "
        "and content again returns the same message.",
        request=PublicChatSendRequestSerializer,
        responses={
            200: PublicChatConversationSerializer,
            400: get_error_schema(
                ["ERROR_REQUEST_BODY_VALIDATION", "ERROR_AGENT_NOT_READY"]
            ),
            401: UNAUTHORIZED,
            404: NOT_FOUND,
            409: get_error_schema(
                [
                    "ERROR_AGENT_MESSAGE_CONFLICT",
                    "ERROR_AGENT_CONVERSATION_WAITING_FOR_APPROVAL",
                    "ERROR_CHAT_RUN_IN_PROGRESS",
                ]
            ),
            429: get_error_schema(["ERROR_AGENT_BUSY"]),
        },
    )
    @map_exceptions(EXCEPTIONS)
    @validate_body(PublicChatSendRequestSerializer, return_validated=True)
    def post(self, request: Request, slug: str, data: dict) -> Response:
        chat = self.get_chat(slug)
        conversation_uuid = self.get_conversation_uuid(request, chat)
        result = AgentVisitorService().send_message(
            chat, conversation_uuid, data["uuid"], data["content"]
        )
        messages = [result.message] + ([result.reply] if result.reply else [])
        return Response(serialize_conversation(messages, result.run_id))


class PublicChatStopView(PublicChatBaseView):
    @extend_schema(
        tags=[TAG],
        operation_id="stop_agent_public_chat_reply",
        parameters=[SLUG_PARAMETER, TOKEN_PARAMETER],
        description="Asks the agent to stop the reply it is writing.",
        request=None,
        responses={200: PublicChatStopSerializer, 401: UNAUTHORIZED, 404: NOT_FOUND},
    )
    @map_exceptions(EXCEPTIONS)
    @transaction.atomic
    def post(self, request: Request, slug: str) -> Response:
        chat = self.get_chat(slug)
        conversation_uuid = self.get_conversation_uuid(request, chat)
        status = AgentVisitorService().stop_reply(chat, conversation_uuid)
        return Response({"status": str(status) if status is not None else None})


class PublicChatWidgetScriptView(APIView):
    authentication_classes = ()
    permission_classes = (AllowAny,)

    @extend_schema(
        tags=[TAG],
        operation_id="get_agent_website_widget_script",
        parameters=[SLUG_PARAMETER],
        description="The script a website embeds to show the chat widget.",
        responses={(200, "text/javascript"): OpenApiTypes.STR, 404: NOT_FOUND},
    )
    @map_exceptions(EXCEPTIONS)
    def get(self, request: Request, slug: str) -> HttpResponse:
        widget = PublicChatHandler().get_widget(slug)
        response = HttpResponse(
            build_widget_script(widget), content_type="text/javascript; charset=utf-8"
        )
        response["Cache-Control"] = f"public, max-age={WIDGET_SCRIPT_MAX_AGE}"
        return response


def filter_record(record: dict[str, Any]) -> dict[str, Any]:
    """
    :param record: A record of a run's stream.
    :return: What a visitor may see of it. Only the text of the answer and how
        the run ended go through; every other record becomes a heartbeat, which
        still moves the visitor's cursor on.
    """

    kind = record["kind"]
    data = record.get("data") or {}
    shared = {"cursor": record.get("cursor"), "replayed": record.get("replayed")}
    if kind in (ChatRunEventKind.TEXT_DELTA, "run.baseline"):
        if data.get("variant") is None:
            return {
                "kind": kind,
                "data": {"segment": data.get("segment"), "text": data.get("text")},
                **shared,
            }
    elif kind == "run.replay_unavailable":
        return {"kind": kind, "data": {"reason": data.get("reason")}, **shared}
    elif kind == ChatRunEventKind.RUN_FINISHED:
        message = data.get("message")
        return {
            "kind": kind,
            "data": {
                "status": data.get("status"),
                "message": serialize_visitor_message(message) if message else None,
            },
            **shared,
        }
    return {"kind": ChatRunEventKind.RUN_HEARTBEAT, "data": {}, **shared}


async def encode_visitor_records(
    run, cursor: str | None, initial_state: dict
) -> AsyncIterator[str]:
    async with aclosing(
        follow_run(run, None, cursor, initial_state=initial_state)
    ) as records:
        async for record in records:
            yield json.dumps(filter_record(record)) + "\n\n"


class PublicChatStreamView(PublicChatBaseView):
    # Django serves HEAD with get, which the stream router wouldn't cap.
    http_method_names = ["get", "options"]

    @extend_schema(
        tags=[TAG],
        operation_id="stream_agent_public_chat_reply",
        parameters=[SLUG_PARAMETER, TOKEN_PARAMETER, PublicChatQuerySerializer],
        description="Follows the reply of the agent as JSON records separated by "
        "blank lines, ending with `run.finished`. A visitor only sees the text of "
        "the answer. Pass the last `cursor` to resume.",
        responses={
            (200, "text/event-stream"): OpenApiTypes.STR,
            400: get_error_schema(["ERROR_QUERY_PARAMETER_VALIDATION"]),
            401: UNAUTHORIZED,
            404: get_error_schema(
                ["ERROR_AGENT_CHANNEL_DOES_NOT_EXIST", "ERROR_CHAT_RUN_DOES_NOT_EXIST"]
            ),
        },
    )
    @map_exceptions(EXCEPTIONS)
    @validate_query_parameters(PublicChatQuerySerializer, return_validated=True)
    def get(self, request: Request, slug: str, query_params: dict):
        chat = self.get_chat(slug)
        conversation_uuid = self.get_conversation_uuid(request, chat)
        set_db_alias("default")
        run = AgentVisitorService().get_run(
            chat, conversation_uuid, query_params["run_id"]
        )
        response = StreamingHttpResponse(
            encode_visitor_records(run, query_params.get("cursor"), serialize_run(run)),
            content_type="text/event-stream",
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response
