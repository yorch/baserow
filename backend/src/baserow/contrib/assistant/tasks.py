from datetime import timedelta

from django.utils import timezone

from baserow.config.celery import app

from .constants import PREDICTION_RETENTION_DAYS


@app.task(queue="export")
def delete_old_unrated_predictions():
    """Delete the predictions older than the retention that nobody rated."""

    from .models import AssistantChatPrediction

    limit = timezone.now() - timedelta(days=PREDICTION_RETENTION_DAYS)
    AssistantChatPrediction.objects.filter(
        ai_response__created_on__lt=limit, human_sentiment__isnull=True
    ).delete()


@app.on_after_finalize.connect
def setup_assistant_periodic_tasks(sender, **kwargs):
    sender.add_periodic_task(
        timedelta(days=1),
        delete_old_unrated_predictions.s(),
        name="assistant-delete-old-unrated-predictions",
    )
