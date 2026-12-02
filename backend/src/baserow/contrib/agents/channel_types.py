from typing import Any

from django.utils.translation import gettext_lazy as _

from rest_framework import serializers

from baserow.contrib.agent.channels.registries import AgentChannelType
from baserow.contrib.agent.models import AgentApplication, AgentChannel
from baserow.core.registries import ImportExportConfig

from .constants import (
    BACKGROUND_GRADIENT,
    BACKGROUND_PLAIN,
    BUTTON_POSITION_LEFT,
    BUTTON_POSITION_RIGHT,
    BUTTON_TEXT_MAX_LENGTH,
    COLOR_PATTERN,
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    TITLE_MAX_LENGTH,
    WELCOME_TEXT_MAX_LENGTH,
)
from .models import PublicChatAgentChannel, WebsiteWidgetAgentChannel


def _color_field() -> serializers.RegexField:
    return serializers.RegexField(
        COLOR_PATTERN,
        required=False,
        allow_blank=True,
        max_length=7,
        help_text="A color as `#rrggbb`, or blank for the default one.",
    )


def _title_field() -> serializers.CharField:
    return serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=TITLE_MAX_LENGTH,
        help_text="Shown above the chat. Blank shows the name of the agent.",
    )


def _welcome_text_field() -> serializers.CharField:
    return serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=WELCOME_TEXT_MAX_LENGTH,
        help_text="Shown before the first message, as markdown.",
    )


PUBLIC_CHAT_REQUEST_FIELDS = {
    "title": _title_field,
    "welcome_text": _welcome_text_field,
    "accent_color": _color_field,
    "background_color": _color_field,
    "background": lambda: serializers.ChoiceField(
        choices=[BACKGROUND_GRADIENT, BACKGROUND_PLAIN],
        required=False,
        help_text="Whether the page has a gradient or a plain background.",
    ),
    "password": lambda: serializers.CharField(
        required=False,
        allow_blank=True,
        write_only=True,
        trim_whitespace=False,
        min_length=PASSWORD_MIN_LENGTH,
        max_length=PASSWORD_MAX_LENGTH,
        help_text="Protects the chat with this password. An empty value removes it.",
    ),
}
WIDGET_REQUEST_FIELDS = {
    "title": _title_field,
    "welcome_text": _welcome_text_field,
    "accent_color": _color_field,
    "button_text": lambda: serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=BUTTON_TEXT_MAX_LENGTH,
        help_text="The text of the button. Blank shows only an icon.",
    ),
    "button_position": lambda: serializers.ChoiceField(
        choices=[BUTTON_POSITION_RIGHT, BUTTON_POSITION_LEFT],
        required=False,
        help_text="The corner of the page where the button sits.",
    ),
}


def _clean_import_value(field: serializers.Field, value: Any) -> Any:
    """
    :param field: The API field that checks the value on a request.
    :param value: A value from an imported file, which can be anything.
    :return: The value the API would accept, text cut to its length, or `empty`
        when it is of no use and the model's default must stand.
    """

    max_length = getattr(field, "max_length", None)
    if isinstance(field, serializers.CharField) and not isinstance(
        field, serializers.RegexField
    ):
        if not isinstance(value, str):
            return ""
        return value[:max_length] if max_length else value
    try:
        return field.run_validation(value)
    except (serializers.ValidationError, TypeError, ValueError):
        return serializers.empty


class PublicChatAgentChannelType(AgentChannelType):
    type = "public_chat"
    model_class = PublicChatAgentChannel
    default_name = _("Public chat")

    request_fields = PUBLIC_CHAT_REQUEST_FIELDS
    allowed_fields = list(PUBLIC_CHAT_REQUEST_FIELDS)
    serializer_field_names = [
        "slug",
        "has_password",
        "title",
        "welcome_text",
        "accent_color",
        "background",
        "background_color",
    ]
    serializer_field_overrides = {
        "slug": serializers.CharField(
            read_only=True, help_text="The secret part of the address of the chat."
        ),
        "has_password": serializers.BooleanField(
            read_only=True, help_text="Whether visitors need a password."
        ),
    }
    request_serializer_field_names = list(PUBLIC_CHAT_REQUEST_FIELDS)
    request_serializer_field_overrides = {
        name: build() for name, build in PUBLIC_CHAT_REQUEST_FIELDS.items()
    }
    # Whether a duplicate keeps the password, which the widget never has.
    has_password = True
    exported_fields = [
        "title",
        "welcome_text",
        "accent_color",
        "background",
        "background_color",
    ]

    def prepare_values(self, values: dict[str, Any]) -> dict[str, Any]:
        values = dict(values)
        for name in ("accent_color", "background_color"):
            if name in values:
                values[name] = values[name].lower()
        if "password" in values:
            values["password"] = PublicChatAgentChannel.hash_password(
                values["password"]
            )
        return values

    def get_name(self, channel: AgentChannel) -> str:
        return channel.title or str(self.default_name)

    def export_serialized(
        self, channel: PublicChatAgentChannel, import_export_config: ImportExportConfig
    ) -> dict[str, Any]:
        serialized = super().export_serialized(channel, import_export_config)
        for name in self.exported_fields:
            serialized[name] = getattr(channel, name)
        if (
            self.has_password
            and import_export_config.is_duplicate
            and not import_export_config.is_template
            and not import_export_config.exclude_sensitive_data
        ):
            serialized["password"] = channel.password
        return serialized

    def import_serialized(
        self,
        agent: AgentApplication,
        serialized: dict[str, Any],
        import_export_config: ImportExportConfig,
        **values: Any,
    ) -> AgentChannel:
        # An imported file can hold anything, so each value must pass the same
        # check as a request, and what fails falls back to the model's default.
        for name in self.exported_fields:
            if name in values:
                continue
            checked = _clean_import_value(
                self.request_fields[name](), serialized.get(name)
            )
            if checked is not serializers.empty:
                values[name] = checked
        if (
            self.has_password
            and import_export_config.is_duplicate
            and not import_export_config.is_template
            and not import_export_config.exclude_sensitive_data
            and isinstance(serialized.get("password"), str)
            and len(serialized["password"]) <= 128
        ):
            values["password"] = serialized["password"]
        return super().import_serialized(
            agent, serialized, import_export_config, **self.prepare_imported(values)
        )

    def prepare_imported(self, values: dict[str, Any]) -> dict[str, Any]:
        """
        :param values: Checked values of an imported channel.
        :return: The values to store. A password is already a hash.
        """

        password = values.pop("password", None)
        prepared = self.prepare_values(values)
        if password is not None:
            prepared["password"] = password
        return prepared


class WebsiteWidgetAgentChannelType(PublicChatAgentChannelType):
    type = "website_widget"
    model_class = WebsiteWidgetAgentChannel
    default_name = _("Website widget")
    has_password = False

    request_fields = WIDGET_REQUEST_FIELDS
    allowed_fields = list(WIDGET_REQUEST_FIELDS)
    serializer_field_names = [
        "slug",
        "title",
        "welcome_text",
        "accent_color",
        "button_text",
        "button_position",
    ]
    serializer_field_overrides = {
        "slug": serializers.CharField(
            read_only=True, help_text="The secret part of the address of the widget."
        ),
    }
    request_serializer_field_names = list(WIDGET_REQUEST_FIELDS)
    request_serializer_field_overrides = {
        name: build() for name, build in WIDGET_REQUEST_FIELDS.items()
    }
    exported_fields = [
        "title",
        "welcome_text",
        "accent_color",
        "button_text",
        "button_position",
    ]
