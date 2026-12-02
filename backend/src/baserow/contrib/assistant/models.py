import uuid

from django.contrib.auth import get_user_model
from django.db import models

from baserow.core.mixins import CreatedAndUpdatedOnMixin
from baserow.core.models import Workspace

User = get_user_model()


class AssistantChat(CreatedAndUpdatedOnMixin, models.Model):
    """One private conversation of a user with the assistant in a workspace."""

    uuid = models.UUIDField(
        unique=True,
        default=uuid.uuid4,
        editable=False,
        help_text="Chosen by the client before its first message.",
    )
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE)
    title = models.CharField(max_length=250, blank=True, default="")
    message_history = models.BinaryField(
        null=True,
        blank=True,
        help_text="The serialized messages of the model, for multi-turn context.",
    )

    class Meta:
        indexes = [models.Index(fields=["user", "workspace", "-updated_on"])]


class AssistantChatMessage(CreatedAndUpdatedOnMixin, models.Model):
    class Role(models.TextChoices):
        HUMAN = "human"
        AI = "ai"

    chat = models.ForeignKey(
        AssistantChat, on_delete=models.CASCADE, related_name="messages"
    )
    role = models.CharField(max_length=10, choices=Role.choices)
    content = models.TextField()
    artifacts = models.JSONField(
        default=dict,
        blank=True,
        help_text="sources, run, run_warning and the steps of the answer.",
    )
    action_group_id = models.UUIDField(
        null=True,
        blank=True,
        help_text="The undo group of everything done to produce this answer.",
    )

    class Meta:
        indexes = [models.Index(fields=["chat", "created_on"])]
        ordering = ["created_on", "id"]


class AssistantChatPrediction(models.Model):
    """The answer to one human message, which the user can rate."""

    class Sentiment(models.IntegerChoices):
        LIKE = 1
        DISLIKE = -1

    human_message = models.OneToOneField(
        AssistantChatMessage, on_delete=models.CASCADE, related_name="+"
    )
    ai_response = models.OneToOneField(
        AssistantChatMessage, on_delete=models.CASCADE, related_name="prediction"
    )
    prediction = models.JSONField(default=dict, blank=True)
    human_sentiment = models.SmallIntegerField(
        choices=Sentiment.choices, null=True, blank=True
    )
    human_feedback = models.TextField(blank=True, default="")

    def get_sentiment_name(self) -> str | None:
        return {1: "LIKE", -1: "DISLIKE"}.get(self.human_sentiment)
