from typing import Any, Type
from uuid import UUID

from django.contrib.contenttypes.models import ContentType
from django.db import DEFAULT_DB_ALIAS

import jwt

from baserow.config.db_routers import set_db_alias
from baserow.contrib.agent.channels.exceptions import AgentChannelDoesNotExist
from baserow.contrib.agent.channels.visitors import AgentVisitorService
from baserow.contrib.agent.models import AgentMessage
from baserow.core.public_sharing import (
    decode_public_access_token,
    encode_public_access_token,
)

from .constants import CONVERSATION_CLAIM, TOKEN_PREFIX
from .models import PublicChatAgentChannel, WebsiteWidgetAgentChannel


class PublicChatHandler:
    """
    Finds the chats visitors open and issues and reads the tokens that prove what a
    visitor may do. Every token is bound to the chat's slug and its current
    password hash, so changing the password closes all of them.
    """

    def get_chat(
        self,
        slug: str,
        model_class: Type[PublicChatAgentChannel] = PublicChatAgentChannel,
    ) -> PublicChatAgentChannel:
        """
        :param slug: The secret in the address of the chat.
        :param model_class: The kind of channel the address must lead to. A plain
            public chat never answers for a widget's slug, nor the other way around.
        :raises AgentChannelDoesNotExist: When no channel of the kind can be used
            now, whatever the reason: it never tells which.
        :return: The channel, with its agent and workspace, read from the primary
            database because a visitor's requests follow each other quickly.
        """

        set_db_alias(DEFAULT_DB_ALIAS)
        queryset = model_class.objects.select_related("agent__workspace").filter(
            slug=slug
        )
        if model_class is PublicChatAgentChannel:
            queryset = queryset.filter(
                content_type=ContentType.objects.get_for_model(PublicChatAgentChannel)
            )
        chat = queryset.first()
        if chat is None:
            raise AgentChannelDoesNotExist
        AgentVisitorService().require_available(chat)
        return chat

    def get_widget(self, slug: str) -> WebsiteWidgetAgentChannel:
        """
        :param slug: The secret in the address of the widget.
        :raises AgentChannelDoesNotExist: When it isn't a widget that can be used.
        :return: The widget.
        """

        return self.get_chat(slug, WebsiteWidgetAgentChannel)

    def create_access_token(self, chat: PublicChatAgentChannel) -> str:
        """
        :param chat: The chat whose password the visitor entered.
        :return: A token that proves the visitor may open the chat.
        """

        return encode_public_access_token(chat.slug, chat.password)

    def create_conversation_token(
        self, chat: PublicChatAgentChannel, conversation_uuid: UUID
    ) -> str:
        """
        :param chat: The chat the conversation belongs to.
        :param conversation_uuid: The uuid of the visitor's conversation.
        :return: A token that proves the holder owns the conversation.
        """

        return encode_public_access_token(
            chat.slug, chat.password, {CONVERSATION_CLAIM: str(conversation_uuid)}
        )

    def read_token(
        self, chat: PublicChatAgentChannel, header_value: str | None
    ) -> dict[str, Any] | None:
        """
        :param chat: The chat the token is for.
        :param header_value: The value of the authorization header: `JWT <token>`.
        :return: The claims of a valid token, or None when there is none, it is
            malformed, or it was issued for another slug or password.
        """

        if not header_value:
            return None
        parts = header_value.split(" ", 1)
        if len(parts) != 2 or parts[0] != TOKEN_PREFIX or not parts[1]:
            return None
        try:
            claims = decode_public_access_token(chat.slug, chat.password, parts[1])
        except jwt.InvalidTokenError:
            return None
        return claims if isinstance(claims, dict) else None

    def get_conversation_uuid(self, claims: dict[str, Any] | None) -> UUID | None:
        """
        :param claims: The claims of a valid token, or None.
        :return: The conversation the token owns, or None for an access token.
        """

        if not claims or CONVERSATION_CLAIM not in claims:
            return None
        try:
            return UUID(str(claims[CONVERSATION_CLAIM]))
        except ValueError:
            return None

    def has_access(
        self, chat: PublicChatAgentChannel, claims: dict[str, Any] | None
    ) -> bool:
        """
        :param chat: The chat.
        :param claims: The claims of the visitor's valid token, or None.
        :return: Whether the visitor may open it: it has no password or the token
            proves they entered it.
        """

        return not chat.has_password or claims is not None


def serialize_visitor_message(message: AgentMessage | dict[str, Any]) -> dict:
    """
    :param message: A message of the conversation, or a saved reply as the run
        finishes with it.
    :return: What a visitor may see of it: never its steps, calls or approvals.
    """

    if isinstance(message, dict):
        return {
            "id": message.get("uuid"),
            "role": message.get("role"),
            "content": message.get("content"),
            "status": message.get("status"),
            "created_on": message.get("created_on"),
        }
    return {
        "id": str(message.uuid),
        "role": message.role,
        "content": message.content,
        "status": message.status,
        "created_on": message.created_on.isoformat(),
    }
