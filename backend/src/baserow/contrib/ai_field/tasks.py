from datetime import datetime, timedelta, timezone
from typing import List, Optional

from django.conf import settings
from django.db.models import Q

from celery_singleton import DuplicateTaskError, Singleton
from loguru import logger

from baserow.celery_singleton_backend import SingletonAutoRescheduleFlag
from baserow.config.celery import app

from .constants import GENERATE_AI_VALUES_JOB_TYPE, SCHEDULED_UPDATE_BATCH_SIZE

PERIODIC_RESCHEDULE_MINUTES = 5
HARD_TIME_LIMIT = settings.CELERY_SEARCH_UPDATE_HARD_TIME_LIMIT


def _get_reschedule_flag(field_id: int) -> SingletonAutoRescheduleFlag:
    return SingletonAutoRescheduleFlag(f"ai_field_generation_lock_{field_id}")


def _schedule_generate_ai_value_generation(field_id: int):
    """
    Starts the task that generates the scheduled rows of the field, after the debounce
    time. If it's already waiting or running, it's asked to run again when it's done.
    """

    try:
        generate_scheduled_ai_field_generation.apply_async(
            args=[field_id],
            countdown=settings.BASEROW_AI_FIELD_AUTO_UPDATE_DEBOUNCE_TIME,
        )
    except DuplicateTaskError:
        _get_reschedule_flag(field_id).set()


@app.task(
    queue="export",
    base=Singleton,
    unique_on="field_id",
    raise_on_duplicate=True,
    lock_expiry=HARD_TIME_LIMIT,
    soft_time_limit=HARD_TIME_LIMIT - 30,
    time_limit=HARD_TIME_LIMIT,
)
def generate_scheduled_ai_field_generation(field_id: int):
    """
    Generates the values of the rows that are scheduled for the field, because a
    field that is referenced by its prompt changed.

    :param field_id: The AI field to generate the values of.
    """

    from baserow.core.jobs.constants import JOB_FAILED
    from baserow.core.jobs.handler import JobHandler

    from .exceptions import AIFieldPromptInvalidError
    from .models import AIField

    field = (
        AIField.objects.filter(id=field_id)
        .select_related("ai_auto_update_user")
        .first()
    )
    if field is None:
        return

    if field.ai_auto_update_user is None:
        # The user the values are generated for is gone, so there is nobody to ask.
        AIField.objects.filter(id=field_id).update(
            ai_auto_update=False, ai_auto_update_user=None
        )
        return

    flag = _get_reschedule_flag(field_id)
    flag.clear()

    try:
        job = JobHandler().create_and_start_job(
            field.ai_auto_update_user,
            GENERATE_AI_VALUES_JOB_TYPE,
            sync=True,
            field_id=field_id,
            is_auto_update=True,
        )
    except AIFieldPromptInvalidError:
        # The scheduled rows stay until the prompt is fixed.
        return
    except Exception as exc:
        logger.warning(
            "The automatic update of AI field {field_id} couldn't start: {error}",
            field_id=field_id,
            error=exc,
        )
        return

    if job.state == JOB_FAILED:
        # The rows stay scheduled, and are retried by the periodic task.
        return

    if flag.is_set():
        _schedule_generate_ai_value_generation(field_id)


@app.task(
    queue="export",
    soft_time_limit=HARD_TIME_LIMIT - 30,
    time_limit=HARD_TIME_LIMIT,
)
def schedule_ai_field_generation(field_id: int, row_ids: Optional[List[int]] = None):
    """
    Schedules rows to get a new value, which is generated after the debounce time.
    Another change of a scheduled row restarts its debounce.

    :param field_id: The AI field to generate values for.
    :param row_ids: The rows to schedule, all the rows of the table when omitted.
    """

    from .models import AIField, AIFieldScheduledUpdate

    if row_ids is None:
        field = AIField.objects.filter(id=field_id).select_related("table").first()
        if field is None:
            return
        row_ids = list(
            field.table.get_model().objects.values_list("id", flat=True).order_by("id")
        )

    now = datetime.now(tz=timezone.utc)
    AIFieldScheduledUpdate.objects.bulk_create(
        [
            AIFieldScheduledUpdate(field_id=field_id, row_id=row_id, updated_on=now)
            for row_id in dict.fromkeys(row_ids)
        ],
        batch_size=SCHEDULED_UPDATE_BATCH_SIZE,
        update_conflicts=True,
        unique_fields=["field_id", "row_id"],
        update_fields=["updated_on"],
    )
    _schedule_generate_ai_value_generation(field_id)


@app.task(
    queue="export",
    base=Singleton,
    raise_on_duplicate=False,
    lock_expiry=HARD_TIME_LIMIT,
    soft_time_limit=HARD_TIME_LIMIT - 30,
    time_limit=HARD_TIME_LIMIT,
)
def periodic_reschedule_old_ai_field_generation():
    """
    Removes the scheduled rows that can't be generated anymore, and starts the
    generation of the other ones, in case the task that should have done so stopped.
    """

    from .models import AIField, AIFieldScheduledUpdate

    cutoff = datetime.now(tz=timezone.utc) - timedelta(
        hours=settings.HOURS_UNTIL_TRASH_PERMANENTLY_DELETED
    )
    auto_updating_field_ids = AIField.objects_and_trash.filter(
        ai_auto_update=True, ai_auto_update_user__isnull=False
    ).values("id")
    AIFieldScheduledUpdate.objects.filter(
        Q(updated_on__lt=cutoff) | ~Q(field_id__in=auto_updating_field_ids)
    ).delete()

    field_ids = (
        AIFieldScheduledUpdate.objects.order_by("field_id")
        .values_list("field_id", flat=True)
        .distinct()
    )
    for field_id in field_ids:
        _schedule_generate_ai_value_generation(field_id)


@app.on_after_finalize.connect
def setup_periodic_tasks(sender, **kwargs):
    sender.add_periodic_task(
        timedelta(minutes=PERIODIC_RESCHEDULE_MINUTES),
        periodic_reschedule_old_ai_field_generation.s(),
    )
