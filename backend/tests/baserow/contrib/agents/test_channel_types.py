from django.urls import reverse

import pytest

from baserow.contrib.agent.channels.handler import AgentChannelHandler
from baserow.contrib.agent.channels.registries import agent_channel_type_registry
from baserow.contrib.agent.models import AgentChannel
from baserow.contrib.agents.models import (
    PublicChatAgentChannel,
    WebsiteWidgetAgentChannel,
)
from baserow.core.handler import CoreHandler
from baserow.core.registries import ImportExportConfig
from baserow.core.trash.handler import TrashHandler


def channels_url(agent, channel=None):
    if channel is None:
        return reverse("api:agent:channels:list", kwargs={"agent_id": agent.id})
    return reverse(
        "api:agent:channels:item",
        kwargs={"agent_id": agent.id, "channel_id": channel.id},
    )


@pytest.fixture
def agent(configured_agent, api_user):
    return configured_agent(user=api_user)


@pytest.mark.django_db
def test_both_types_are_registered():
    assert agent_channel_type_registry.get("public_chat").model_class is (
        PublicChatAgentChannel
    )
    assert agent_channel_type_registry.get("website_widget").model_class is (
        WebsiteWidgetAgentChannel
    )


@pytest.mark.django_db
def test_create_public_chat_hashes_the_password_and_never_returns_it(api_client, agent):
    response = api_client.post(
        channels_url(agent),
        {
            "type": "public_chat",
            "enabled": True,
            "title": "Help",
            "welcome_text": "Hello",
            "accent_color": "#AABBCC",
            "background": "plain",
            "background_color": "#00FF00",
            "password": "long enough",
        },
    )

    assert response.status_code == 200, response.json()
    data = response.json()
    assert "password" not in data
    assert data["has_password"] is True
    assert data["accent_color"] == "#aabbcc" and data["background_color"] == "#00ff00"
    assert set(data) == {
        "id",
        "type",
        "enabled",
        "slug",
        "has_password",
        "title",
        "welcome_text",
        "accent_color",
        "background",
        "background_color",
    }
    channel = PublicChatAgentChannel.objects.get(id=data["id"])
    assert channel.password != "long enough" and channel.check_password("long enough")
    assert not channel.check_password("wrong")
    assert data["slug"] == channel.slug and len(channel.slug) >= 32


@pytest.mark.django_db
def test_update_can_set_and_remove_the_password(api_client, agent):
    channel = PublicChatAgentChannel.objects.create(agent=agent)

    set_response = api_client.patch(
        channels_url(agent, channel), {"password": "12345678"}
    )
    assert set_response.json()["has_password"] is True
    cleared = api_client.patch(channels_url(agent, channel), {"password": ""})

    assert cleared.status_code == 200
    assert cleared.json()["has_password"] is False
    channel.refresh_from_db()
    assert channel.password == ""


@pytest.mark.django_db
@pytest.mark.parametrize(
    "values",
    [
        {"password": "short"},
        {"accent_color": "red"},
        {"accent_color": "#12345"},
        {"background": "stripes"},
        {"title": "x" * 161},
        {"welcome_text": "x" * 2001},
    ],
)
def test_invalid_public_chat_values_are_refused(api_client, agent, values):
    response = api_client.post(channels_url(agent), {"type": "public_chat", **values})

    assert response.status_code == 400
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"


@pytest.mark.django_db
def test_a_blank_color_is_allowed(api_client, agent):
    response = api_client.post(
        channels_url(agent), {"type": "public_chat", "accent_color": ""}
    )

    assert response.status_code == 200


@pytest.mark.django_db
def test_widget_has_its_own_fields_and_no_password(api_client, agent):
    response = api_client.post(
        channels_url(agent),
        {
            "type": "website_widget",
            "title": "Widget",
            "button_text": "Ask",
            "button_position": "bottom_left",
            "password": "ignored password",
        },
    )

    assert response.status_code == 200, response.json()
    data = response.json()
    assert set(data) == {
        "id",
        "type",
        "enabled",
        "slug",
        "title",
        "welcome_text",
        "accent_color",
        "button_text",
        "button_position",
    }
    widget = WebsiteWidgetAgentChannel.objects.get(id=data["id"])
    assert widget.password == ""
    assert widget.button_position == "bottom_left"


@pytest.mark.django_db
def test_widget_button_values_are_validated(api_client, agent):
    too_long = api_client.post(
        channels_url(agent), {"type": "website_widget", "button_text": "x" * 61}
    )
    bad_position = api_client.post(
        channels_url(agent), {"type": "website_widget", "button_position": "middle"}
    )

    assert too_long.status_code == 400 and bad_position.status_code == 400


@pytest.mark.django_db
def test_listing_returns_the_fields_of_each_type(api_client, agent):
    PublicChatAgentChannel.objects.create(agent=agent, title="A")
    WebsiteWidgetAgentChannel.objects.create(agent=agent, title="B")

    data = api_client.get(channels_url(agent)).json()

    assert [(item["type"], item["title"]) for item in data] == [
        ("public_chat", "A"),
        ("website_widget", "B"),
    ]


@pytest.mark.django_db
def test_names_for_the_trash_and_the_audit_log(agent):
    plain = PublicChatAgentChannel.objects.create(agent=agent)
    titled = PublicChatAgentChannel.objects.create(agent=agent, title="Titled")
    widget = WebsiteWidgetAgentChannel.objects.create(agent=agent)
    registry = agent_channel_type_registry

    assert registry.get_for_channel(plain).get_name(plain) == "Public chat"
    assert registry.get_for_channel(titled).get_name(titled) == "Titled"
    assert registry.get_for_channel(widget).get_name(widget) == "Website widget"


@pytest.mark.django_db
def test_trash_and_restore_a_channel(api_client, api_user, agent):
    channel = PublicChatAgentChannel.objects.create(agent=agent)

    response = api_client.delete(channels_url(agent, channel))

    assert response.status_code == 204
    assert not AgentChannel.objects.filter(id=channel.id).exists()
    TrashHandler.restore_item(
        api_user,
        "agent_channel",
        channel.id,
    )
    assert AgentChannel.objects.filter(id=channel.id).exists()


def export_config(**kwargs):
    return ImportExportConfig(include_permission_data=False, **kwargs)


@pytest.mark.django_db
def test_import_makes_disabled_copies_with_a_new_slug_and_no_password(agent):
    channel = PublicChatAgentChannel.objects.create(
        agent=agent,
        title="Original",
        welcome_text="Welcome",
        accent_color="#112233",
        background="plain",
        background_color="#445566",
        password=PublicChatAgentChannel.hash_password("long enough"),
    )
    widget = WebsiteWidgetAgentChannel.objects.create(
        agent=agent, button_text="Go", button_position="bottom_left"
    )
    config = export_config()
    exported = AgentChannelHandler().export_channels(agent, config)

    assert "slug" not in exported[0] and "password" not in exported[0]
    imported = AgentChannelHandler().import_channels(agent, exported, {}, config)

    copy, widget_copy = imported
    assert copy.enabled is False and copy.slug != channel.slug
    assert (copy.title, copy.welcome_text, copy.accent_color) == (
        "Original",
        "Welcome",
        "#112233",
    )
    assert copy.background == "plain" and copy.password == ""
    assert widget_copy.button_text == "Go" and widget_copy.slug != widget.slug


@pytest.mark.django_db
def test_a_duplicate_keeps_the_password_hash_only_for_the_same_instance(agent):
    channel = PublicChatAgentChannel.objects.create(
        agent=agent, password=PublicChatAgentChannel.hash_password("long enough")
    )
    handler = AgentChannelHandler()
    duplicate = export_config(is_duplicate=True, exclude_sensitive_data=False)
    template = export_config(
        is_duplicate=True, is_template=True, exclude_sensitive_data=False
    )
    plain = export_config(is_duplicate=True)

    assert handler.export_channels(agent, duplicate)[0]["password"] == channel.password
    assert "password" not in handler.export_channels(agent, template)[0]
    assert "password" not in handler.export_channels(agent, plain)[0]
    copy = handler.import_channels(
        agent, handler.export_channels(agent, duplicate), {}, duplicate
    )[0]
    assert copy.password == channel.password and copy.check_password("long enough")


@pytest.mark.django_db
def test_a_widget_never_exports_a_password(agent):
    widget = WebsiteWidgetAgentChannel.objects.create(agent=agent)
    duplicate = export_config(is_duplicate=True, exclude_sensitive_data=False)

    assert "password" not in AgentChannelHandler().export_channels(agent, duplicate)[0]
    assert widget.password == ""


@pytest.mark.django_db
def test_importing_sanitizes_every_value(agent):
    handler = AgentChannelHandler()
    serialized = [
        {
            "id": 1,
            "type": "public_chat",
            "title": "t" * 500,
            "welcome_text": ["not a string"],
            "accent_color": "<script>",
            "background": "stripes",
            "background_color": "#ABCDEF",
            "password": "not honoured outside a duplicate",
        },
        {
            "id": 2,
            "type": "website_widget",
            "title": 12,
            "button_text": "b" * 100,
            "button_position": {"x": 1},
            "password": "x",
        },
    ]

    channel, widget = handler.import_channels(agent, serialized, {}, export_config())

    assert channel.title == "t" * 160
    assert channel.welcome_text == ""
    assert channel.accent_color == ""
    assert channel.background == "gradient"
    assert channel.background_color == "#abcdef"
    assert channel.password == ""
    assert widget.title == ""
    assert widget.button_text == "b" * 60
    assert widget.button_position == "bottom_right"
    assert widget.password == ""


@pytest.mark.django_db
def test_duplicating_an_agent_copies_channels_disabled(api_user, agent):
    PublicChatAgentChannel.objects.create(agent=agent, title="Copy me")

    copy = CoreHandler().duplicate_application(api_user, agent).specific

    channel = copy.channels.get()
    assert channel.enabled is False
    assert channel.specific.title == "Copy me"
