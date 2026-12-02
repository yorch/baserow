"""
Agent channel and participation tools shared by the clients that act for a user,
see ``baserow.core.tools``.
"""

from typing import Annotated, Any, Literal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db.models import Q

from pydantic import Field
from rest_framework.exceptions import ValidationError

from baserow.contrib.agent.channels.actions import (
    CreateAgentChannelActionType,
    DeleteAgentChannelActionType,
    UpdateAgentChannelActionType,
)
from baserow.contrib.agent.channels.registries import agent_channel_type_registry
from baserow.contrib.agent.channels.service import AgentChannelService
from baserow.contrib.agent.models import AgentApplication, AgentChannel
from baserow.contrib.agent.operations import ReadAgentConfigurationOperationType
from baserow.contrib.agent.service import AgentService
from baserow.core.action.registries import action_type_registry
from baserow.core.models import WorkspaceUser
from baserow.core.operations import UpdateApplicationOperationType
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.applications import get_application_in_workspace
from baserow.core.tools.errors import ToolInputError

from .actions import UpdateAgentParticipationRuleActionType
from .constants import CAPABILITIES, ROLES
from .exceptions import AgentParticipationInvalid, UnknownAgentCapability
from .models import PublicChatAgentChannel
from .participation import AgentParticipationService
from .widget import get_chat_url

User = get_user_model()
MAX_OPTIONS = 100


def _get_agent(ctx: ToolContext, agent_id: int) -> AgentApplication:
    return get_application_in_workspace(ctx, agent_id, AgentApplication)


def _describe_channel(channel: AgentChannel) -> dict[str, Any]:
    """
    :param channel: A channel of its type.
    :return: What a client needs to use it: its settings, and for the public ones
        the link or the code that shows them. Passwords are never shown.
    """

    channel_type = agent_channel_type_registry.get_for_channel(channel)
    result: dict[str, Any] = {
        "id": channel.id,
        "type": channel_type.type,
        "enabled": channel.enabled,
    }
    if isinstance(channel, PublicChatAgentChannel):
        for name in channel_type.serializer_field_names:
            if name != "has_password":
                result[name] = getattr(channel, name)
        if channel_type.has_password:
            result["has_password"] = channel.has_password
            result["public_link"] = get_chat_url(channel.slug, embedded=False)
        else:
            base = settings.PUBLIC_BACKEND_URL.rstrip("/")
            result["embed_code"] = (
                f'<script src="{base}/api/agent/public-chat/{channel.slug}/widget.js" '
                "async></script>"
            )
    return result


def _clean_values(channel_type, values: dict[str, Any]) -> dict[str, Any]:
    """
    :param channel_type: The type of the channel.
    :param values: The settings a client sent, without the unset ones.
    :raises ToolInputError: When a setting isn't one the type accepts or is invalid.
    :return: The values as the REST API would accept them.
    """

    fields = channel_type.request_serializer_field_overrides
    cleaned = {}
    for name, value in values.items():
        if name not in fields:
            raise ToolInputError(f"A {channel_type.type} has no setting '{name}'.")
        try:
            cleaned[name] = fields[name].run_validation(value)
        except ValidationError as error:
            raise ToolInputError(f"{name}: {' '.join(map(str, error.detail))}")
    return cleaned


@tool_execution
def list_agent_channels(
    ctx: ToolContext,
    agent_id: Annotated[int, Field(description="The ID of the agent.")],
) -> dict[str, Any]:
    """
    List the channels of an agent: the public chats and website widgets through
    which people outside the workspace talk to it, with their settings and, for a
    public chat, its link, and for a widget, the code to embed.
    """

    agent = _get_agent(ctx, agent_id)
    channels = AgentChannelService().list_channels(ctx.user, agent.id)
    return {"channels": [_describe_channel(channel) for channel in channels]}


@tool_execution
def create_agent_channel(
    ctx: ToolContext,
    agent_id: Annotated[int, Field(description="The ID of the agent.")],
    type: Annotated[
        Literal["public_chat", "website_widget"],
        Field(description="A page with its own link, or a chat button for websites."),
    ],
    enabled: Annotated[bool, Field(description="Whether visitors can use it.")] = True,
    title: Annotated[str | None, Field(description="Shown above the chat.")] = None,
    welcome_text: Annotated[
        str | None, Field(description="Markdown shown before the first message.")
    ] = None,
    accent_color: Annotated[
        str | None, Field(description="A color as #rrggbb.")
    ] = None,
    password: Annotated[
        str | None,
        Field(description="Public chat only: 8 or more characters protecting it."),
    ] = None,
    background: Annotated[
        Literal["gradient", "plain"] | None,
        Field(description="Public chat only: the style of the page."),
    ] = None,
    background_color: Annotated[
        str | None, Field(description="Public chat only: a color as #rrggbb.")
    ] = None,
    button_text: Annotated[
        str | None, Field(description="Widget only: the text of the button.")
    ] = None,
    button_position: Annotated[
        Literal["bottom_right", "bottom_left"] | None,
        Field(description="Widget only: the corner of the button."),
    ] = None,
) -> dict[str, Any]:
    """
    Add a public chat or a website widget to an agent. A chat is open to anyone with
    its link and can use every tool that doesn't ask first, so be careful.
    """

    agent = _get_agent(ctx, agent_id)
    channel_type = agent_channel_type_registry.get(type)
    given = {
        name: value
        for name, value in {
            "title": title,
            "welcome_text": welcome_text,
            "accent_color": accent_color,
            "password": password,
            "background": background,
            "background_color": background_color,
            "button_text": button_text,
            "button_position": button_position,
        }.items()
        if value is not None
    }
    values = _clean_values(channel_type, given)
    channel = action_type_registry.get_by_type(CreateAgentChannelActionType).do(
        ctx.user, agent.id, type, enabled=enabled, **values
    )
    return _describe_channel(channel)


@tool_execution
def update_agent_channel(
    ctx: ToolContext,
    agent_id: Annotated[int, Field(description="The ID of the agent.")],
    channel_id: Annotated[int, Field(description="The ID of the channel.")],
    enabled: Annotated[bool | None, Field(description="Switch it on or off.")] = None,
    title: Annotated[str | None, Field(description="Shown above the chat.")] = None,
    welcome_text: Annotated[
        str | None, Field(description="Markdown shown before the first message.")
    ] = None,
    accent_color: Annotated[
        str | None, Field(description="A color as #rrggbb, or empty to reset.")
    ] = None,
    password: Annotated[
        str | None,
        Field(
            description="Public chat only: the new password, or an empty text to "
            "remove it. Changing it signs every visitor out."
        ),
    ] = None,
    background: Annotated[
        Literal["gradient", "plain"] | None,
        Field(description="Public chat only: the style of the page."),
    ] = None,
    background_color: Annotated[
        str | None, Field(description="Public chat only: a color as #rrggbb.")
    ] = None,
    button_text: Annotated[
        str | None, Field(description="Widget only: the text of the button.")
    ] = None,
    button_position: Annotated[
        Literal["bottom_right", "bottom_left"] | None,
        Field(description="Widget only: the corner of the button."),
    ] = None,
) -> dict[str, Any]:
    """
    Change the settings of a channel of an agent. Only the given settings change.
    """

    agent = _get_agent(ctx, agent_id)
    channel = AgentChannelService().get_channel(ctx.user, agent.id, channel_id)
    channel_type = agent_channel_type_registry.get_for_channel(channel)
    given = {
        name: value
        for name, value in {
            "title": title,
            "welcome_text": welcome_text,
            "accent_color": accent_color,
            "password": password,
            "background": background,
            "background_color": background_color,
            "button_text": button_text,
            "button_position": button_position,
        }.items()
        if value is not None
    }
    values = _clean_values(channel_type, given)
    if enabled is not None:
        values["enabled"] = enabled
    channel = action_type_registry.get_by_type(UpdateAgentChannelActionType).do(
        ctx.user, agent.id, channel_id, **values
    )
    return _describe_channel(channel)


@tool_execution
def delete_agent_channel(
    ctx: ToolContext,
    agent_id: Annotated[int, Field(description="The ID of the agent.")],
    channel_id: Annotated[int, Field(description="The ID of the channel.")],
) -> dict[str, Any]:
    """
    Move a channel of an agent to the trash, where it can be restored. Its link or
    widget stops working at once.
    """

    agent = _get_agent(ctx, agent_id)
    action_type_registry.get_by_type(DeleteAgentChannelActionType).do(
        ctx.user, agent.id, channel_id
    )
    return {"deleted": True, "channel_id": channel_id}


def _describe_participation(described: dict[str, Any]) -> dict[str, Any]:
    return {
        capability: {
            "role": rule["role"],
            "users": [
                {"id": user.id, "name": user.first_name} for user in rule["users"]
            ],
        }
        for capability, rule in described.items()
    }


@tool_execution
def get_agent_participation(
    ctx: ToolContext,
    agent_id: Annotated[int, Field(description="The ID of the agent.")],
) -> dict[str, Any]:
    """
    Show who may chat with an agent (`chat`), approve its tool calls that ask first
    (`approve`) and continue the conversations its triggers started (`continue`).
    A role is EDITOR (every member), ADMIN (workspace admins), CUSTOM (the listed
    people) or NOBODY.
    """

    agent = _get_agent(ctx, agent_id)
    described = AgentParticipationService().get_rules(ctx.user, agent.id)
    return _describe_participation(described)


@tool_execution
def update_agent_participation(
    ctx: ToolContext,
    agent_id: Annotated[int, Field(description="The ID of the agent.")],
    capability: Annotated[
        Literal["chat", "approve", "continue"],
        Field(description="What the rule decides."),
    ],
    role: Annotated[
        Literal["EDITOR", "ADMIN", "CUSTOM", "NOBODY"],
        Field(
            description="Every member, only admins, the listed people, or nobody. "
            "Nobody can't approve. Saving the default removes the rule."
        ),
    ],
    user_ids: Annotated[
        list[int],
        Field(
            max_length=MAX_OPTIONS,
            description="The people of a CUSTOM role, otherwise empty.",
        ),
    ] = [],  # noqa: B006
) -> dict[str, Any]:
    """
    Set who may chat with an agent, approve its tool calls or continue its trigger
    conversations. Replaces the rule of the capability.
    """

    agent = _get_agent(ctx, agent_id)
    users = list(User.objects.filter(id__in=user_ids).order_by("first_name", "id"))
    if len(users) != len(set(user_ids)):
        raise ToolInputError("Choose people in this workspace.")
    try:
        action_type_registry.get_by_type(UpdateAgentParticipationRuleActionType).do(
            ctx.user, agent.id, capability, role, users
        )
    except AgentParticipationInvalid as error:
        raise ToolInputError(f"{error.field}: {error.message}")
    except UnknownAgentCapability:
        raise ToolInputError(f"capability must be one of {', '.join(CAPABILITIES)}.")
    described = AgentParticipationService().get_rules(ctx.user, agent.id)
    return _describe_participation(described)


@tool_execution
def list_agent_participation_options(
    ctx: ToolContext,
    agent_id: Annotated[int, Field(description="The ID of the agent.")],
    search: Annotated[
        str | None, Field(description="Part of a name or an email address.")
    ] = None,
) -> dict[str, Any]:
    """
    List the people a CUSTOM participation rule of an agent can name: the members
    of its workspace.
    """

    agent = _get_agent(ctx, agent_id)
    AgentService().get_authorized_agent(
        ctx.user,
        agent.id,
        UpdateApplicationOperationType.type,
        ReadAgentConfigurationOperationType.type,
    )
    members = User.objects.filter(
        id__in=WorkspaceUser.objects.filter(workspace_id=agent.workspace_id).values(
            "user_id"
        )
    )
    if search:
        members = members.filter(
            Q(first_name__icontains=search) | Q(email__icontains=search)
        )
    return {
        "users": [
            {"id": user.id, "name": user.first_name, "email": user.email}
            for user in members.order_by("first_name", "id")[:MAX_OPTIONS]
        ],
        "roles": list(ROLES),
    }
