import secrets

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.db import models

from baserow.contrib.agent.models import AgentApplication, AgentChannel

from .constants import (
    BACKGROUND_GRADIENT,
    BACKGROUND_PLAIN,
    BUTTON_POSITION_LEFT,
    BUTTON_POSITION_RIGHT,
    BUTTON_TEXT_MAX_LENGTH,
    CAPABILITIES,
    DEFAULT_BUTTON_TEXT,
    TITLE_MAX_LENGTH,
)


class PublicChatAgentChannel(AgentChannel):
    """A page with its own secret link where anyone can talk to the agent."""

    class Background(models.TextChoices):
        GRADIENT = BACKGROUND_GRADIENT, "Gradient"
        PLAIN = BACKGROUND_PLAIN, "Plain"

    slug = models.SlugField(
        max_length=64,
        unique=True,
        default=secrets.token_urlsafe,
        help_text="The secret part of the address of the chat.",
    )
    # A password hash, empty when anyone with the link may chat.
    password = models.CharField(max_length=128, blank=True, default="", db_default="")
    title = models.CharField(
        max_length=TITLE_MAX_LENGTH, blank=True, default="", db_default=""
    )
    welcome_text = models.TextField(blank=True, default="", db_default="")
    accent_color = models.CharField(max_length=7, blank=True, default="", db_default="")
    background_color = models.CharField(
        max_length=7, blank=True, default="", db_default=""
    )
    background = models.CharField(
        max_length=16,
        choices=Background.choices,
        default=BACKGROUND_GRADIENT,
        db_default=BACKGROUND_GRADIENT,
    )

    @property
    def has_password(self) -> bool:
        return bool(self.password)

    @staticmethod
    def hash_password(raw_password: str) -> str:
        """
        :param raw_password: The password a member chose, or "" for none.
        :return: The hash to store, or "" when there is no password.
        """

        return make_password(raw_password) if raw_password else ""

    def check_password(self, raw_password: str) -> bool:
        """
        :param raw_password: The password a visitor entered.
        :return: Whether it opens the chat, which a chat without a password
            always does.
        """

        return not self.password or check_password(raw_password, self.password)


class WebsiteWidgetAgentChannel(PublicChatAgentChannel):
    """A chat button and panel that any website embeds with one script tag."""

    class ButtonPosition(models.TextChoices):
        RIGHT = BUTTON_POSITION_RIGHT, "Bottom right"
        LEFT = BUTTON_POSITION_LEFT, "Bottom left"

    button_text = models.CharField(
        max_length=BUTTON_TEXT_MAX_LENGTH,
        blank=True,
        default=DEFAULT_BUTTON_TEXT,
        db_default=DEFAULT_BUTTON_TEXT,
    )
    button_position = models.CharField(
        max_length=16,
        choices=ButtonPosition.choices,
        default=BUTTON_POSITION_RIGHT,
        db_default=BUTTON_POSITION_RIGHT,
    )


class AgentParticipationRule(models.Model):
    """
    Who may chat with an agent, approve its held calls or continue the conversations
    its triggers started. An agent without a rule for a capability uses its default.
    """

    agent = models.ForeignKey(
        AgentApplication, on_delete=models.CASCADE, related_name="participation_rules"
    )
    capability = models.CharField(
        max_length=12, choices=[(name, name) for name in CAPABILITIES]
    )
    role = models.CharField(max_length=12)
    users = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["agent", "capability"], name="agent_capability_unique"
            )
        ]
