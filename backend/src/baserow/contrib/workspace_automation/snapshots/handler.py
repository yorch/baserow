from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.utils import timezone as django_timezone

from loguru import logger

from baserow.contrib.database.exceptions import (
    DatabaseSnapshotMaxLocksExceededException,
)
from baserow.contrib.integrations.core.constants import PERIODIC_INTERVAL_MINUTE
from baserow.contrib.integrations.core.utils import calculate_next_periodic_run
from baserow.core.datetime import get_timezones
from baserow.core.exceptions import ApplicationOperationNotSupported
from baserow.core.models import Application, Snapshot, Workspace
from baserow.core.registries import application_type_registry
from baserow.core.snapshots.exceptions import (
    MaximumSnapshotsReached,
    MaxSnapshotsFullOfProtected,
    MaxSnapshotsIsZero,
    SnapshotIsBeingCreated,
)
from baserow.core.snapshots.handler import SnapshotHandler
from baserow.core.snapshots.quota_handler import SnapshotQuotaHandler
from baserow.core.utils import Progress

from ..models import AutomaticSnapshotLastRun, AutomaticSnapshotSchedule
from .constants import (
    DUE_SCHEDULES_BATCH_SIZE,
    ERROR_DELETED_RIGHT_AWAY,
    ERROR_GENERIC,
    ERROR_NO_ROOM,
    ERROR_NOT_SUPPORTED,
    INTERVAL_LENGTH_MINUTES,
    STATE_OFF,
    STATE_OWN_SCHEDULE,
    STATE_WORKSPACE_DEFAULT,
)
from .exceptions import (
    AutomaticSnapshotScheduleAlreadyExists,
    AutomaticSnapshotScheduleDoesNotExist,
    AutomaticSnapshotScheduleIntervalTooShort,
    AutomaticSnapshotScheduleInvalid,
)

SCHEDULE_FIELDS = (
    "enabled",
    "interval",
    "timezone",
    "minute",
    "hour",
    "day_of_week",
    "day_of_month",
)


def get_min_interval_minutes() -> int:
    """
    :return: The shortest time between two automatic snapshots, in minutes.
    """

    return max(
        1,
        int(
            getattr(
                settings,
                "BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_MIN_INTERVAL_MINUTES",
                60,
            )
        ),
    )


def get_interval_length_minutes(interval: str, minute: int) -> int:
    """
    :return: How many minutes there are between two runs of the interval.
    """

    if interval == PERIODIC_INTERVAL_MINUTE:
        return minute
    return INTERVAL_LENGTH_MINUTES[interval]


class AutomaticSnapshotScheduleHandler:
    """
    Manages the schedules of the automatic snapshots. It doesn't check permissions,
    that is done by the service.
    """

    # Reading

    def get_workspace_default(
        self, workspace: Workspace
    ) -> Optional[AutomaticSnapshotSchedule]:
        return AutomaticSnapshotSchedule.objects.filter(
            workspace=workspace, application__isnull=True
        ).first()

    def get_application_schedule(
        self, application: Application
    ) -> Optional[AutomaticSnapshotSchedule]:
        return AutomaticSnapshotSchedule.objects.filter(application=application).first()

    def get_application_schedules(
        self, workspace: Workspace, application_ids: Optional[Iterable[int]] = None
    ) -> QuerySet:
        queryset = AutomaticSnapshotSchedule.objects.filter(
            workspace=workspace, application__isnull=False
        )
        if application_ids is not None:
            queryset = queryset.filter(application_id__in=list(application_ids))
        return queryset

    def get_last_run(self, application: Application):
        return AutomaticSnapshotLastRun.objects.filter(application=application).first()

    def get_state(self, own_schedule: Optional[AutomaticSnapshotSchedule]) -> str:
        """
        :return: Whether the application follows the workspace default, has its own
            schedule or opted out of snapshots.
        """

        if own_schedule is None:
            return STATE_WORKSPACE_DEFAULT
        return STATE_OWN_SCHEDULE if own_schedule.enabled else STATE_OFF

    # Validation

    def _validate(
        self, schedule: AutomaticSnapshotSchedule, check_min_interval: bool = True
    ):
        if schedule.timezone not in get_timezones():
            raise AutomaticSnapshotScheduleInvalid("The timezone is not valid.")
        if not 0 <= schedule.hour <= 23:
            raise AutomaticSnapshotScheduleInvalid("The hour must be between 0-23.")
        if not 0 <= schedule.day_of_week <= 6:
            raise AutomaticSnapshotScheduleInvalid(
                "The day of the week must be between 0-6."
            )
        if not 1 <= schedule.day_of_month <= 31:
            raise AutomaticSnapshotScheduleInvalid(
                "The day of the month must be between 1-31."
            )
        if schedule.interval == PERIODIC_INTERVAL_MINUTE:
            if schedule.minute < 1:
                raise AutomaticSnapshotScheduleInvalid(
                    "The number of minutes between runs must be at least 1."
                )
        elif not 0 <= schedule.minute <= 59:
            raise AutomaticSnapshotScheduleInvalid("The minute must be between 0-59.")

        if check_min_interval:
            min_interval = get_min_interval_minutes()
            length = get_interval_length_minutes(schedule.interval, schedule.minute)
            if length < min_interval:
                raise AutomaticSnapshotScheduleIntervalTooShort(min_interval)

    def calculate_next_run_at(
        self,
        schedule: AutomaticSnapshotSchedule,
        from_time: Optional[datetime] = None,
    ) -> Optional[datetime]:
        return calculate_next_periodic_run(
            schedule.interval,
            schedule.minute,
            schedule.hour,
            schedule.day_of_week,
            schedule.day_of_month,
            from_time=from_time or django_timezone.now(),
            tz=schedule.timezone,
        )

    # Writing

    def create_schedule(
        self,
        workspace: Workspace,
        application: Optional[Application] = None,
        **values: Any,
    ) -> AutomaticSnapshotSchedule:
        """
        Adds a schedule for the given application, or the workspace-wide default
        schedule when `application` is None.

        :raises AutomaticSnapshotScheduleAlreadyExists: If a schedule already exists.
        :raises AutomaticSnapshotScheduleInvalid: When a value is out of range.
        :raises AutomaticSnapshotScheduleIntervalTooShort: When it runs too often.
        :raises ApplicationOperationNotSupported: When the application type doesn't
            support snapshots.
        """

        if application is not None:
            app_type = application_type_registry.get_by_model(
                application.specific_class
            )
            if not app_type.supports_snapshots:
                raise ApplicationOperationNotSupported()
            existing = self.get_application_schedule(application)
        else:
            existing = self.get_workspace_default(workspace)
        if existing is not None:
            raise AutomaticSnapshotScheduleAlreadyExists()

        schedule = AutomaticSnapshotSchedule(
            workspace=workspace,
            application=application,
            **{key: value for key, value in values.items() if key in SCHEDULE_FIELDS},
        )
        self._validate(schedule)
        schedule.next_run_at = self.calculate_next_run_at(schedule)
        try:
            with transaction.atomic():
                schedule.save()
        except IntegrityError:
            raise AutomaticSnapshotScheduleAlreadyExists()
        return schedule

    def update_schedule(
        self, schedule: AutomaticSnapshotSchedule, **values: Any
    ) -> AutomaticSnapshotSchedule:
        """
        Updates the schedule. The minimum interval is only checked when the interval
        or its minute changes, so that an old schedule can still be turned off or
        edited after the minimum was raised.
        """

        original_interval, original_minute = schedule.interval, schedule.minute
        for key, value in values.items():
            if key in SCHEDULE_FIELDS:
                setattr(schedule, key, value)

        interval_changed = (
            schedule.interval != original_interval or schedule.minute != original_minute
        )
        self._validate(schedule, check_min_interval=interval_changed)
        schedule.next_run_at = self.calculate_next_run_at(schedule)
        schedule.save()
        return schedule

    def delete_schedule(self, schedule: AutomaticSnapshotSchedule) -> None:
        """
        Deletes the schedule. The snapshots it already created are kept.
        """

        schedule.delete()

    def restore_schedule(
        self,
        workspace: Workspace,
        application: Optional[Application],
        values: Dict[str, Any],
    ) -> AutomaticSnapshotSchedule:
        """
        Recreates a schedule with the exact values it had, which is used to undo a
        deletion. The minimum interval isn't enforced, because the user had the
        schedule already.
        """

        schedule = AutomaticSnapshotSchedule(
            workspace=workspace,
            application=application,
            **{key: value for key, value in values.items() if key in SCHEDULE_FIELDS},
        )
        schedule.next_run_at = self.calculate_next_run_at(schedule)
        try:
            with transaction.atomic():
                schedule.save()
        except IntegrityError:
            raise AutomaticSnapshotScheduleAlreadyExists()
        return schedule

    def apply_bulk(
        self,
        workspace: Workspace,
        applications: List[Application],
        values: Dict[str, Any],
    ) -> None:
        """
        Gives every application its own copy of the schedule, creating or updating
        the one it has. The omitted values get their defaults.
        """

        values = {key: value for key, value in values.items() if key in SCHEDULE_FIELDS}
        values["enabled"] = True
        existing = {
            schedule.application_id: schedule
            for schedule in self.get_application_schedules(
                workspace, [application.id for application in applications]
            )
        }
        defaults = {
            field: AutomaticSnapshotSchedule._meta.get_field(field).get_default()
            for field in SCHEDULE_FIELDS
        }
        for application in applications:
            schedule = existing.get(application.id)
            if schedule is None:
                self.create_schedule(workspace, application, **values)
            else:
                self.update_schedule(schedule, **{**defaults, **values})

    def reset_bulk(self, workspace: Workspace, applications: List[Application]) -> None:
        self.get_application_schedules(
            workspace, [application.id for application in applications]
        ).delete()

    # Coverage and execution

    def get_covered_applications(self, schedule: AutomaticSnapshotSchedule) -> QuerySet:
        """
        :return: The applications the schedule snapshots. The default schedule of
            the workspace covers every application that has no schedule of its own,
            not even a disabled one.
        """

        queryset = Application.objects_without_shared.filter(
            workspace_id=schedule.workspace_id, workspace__trashed=False
        )
        if schedule.application_id:
            return queryset.filter(id=schedule.application_id)
        return queryset.filter(automatic_snapshot_schedules__isnull=True)

    def run_due_schedules(self, now: Optional[datetime] = None) -> List[int]:
        """
        Moves the due schedules to their next run. It must be called inside of a
        transaction. The caller has to start the snapshots of the returned ids once
        the transaction is committed.

        :param now: The current time, truncated to the minute.
        :return: The ids of the schedules that are due.
        """

        now = (now or django_timezone.now()).replace(second=0, microsecond=0)
        min_interval = get_min_interval_minutes()
        due = list(
            AutomaticSnapshotSchedule.objects.select_for_update(
                skip_locked=True, of=("self",)
            )
            .filter(enabled=True, next_run_at__lte=now, workspace__trashed=False)
            .order_by("next_run_at", "id")[:DUE_SCHEDULES_BATCH_SIZE]
        )

        due_ids = []
        for schedule in due:
            try:
                with transaction.atomic():
                    schedule.next_run_at = self._next_run_after(
                        schedule, now, min_interval
                    )
                    schedule.save(update_fields=["next_run_at"])
                due_ids.append(schedule.id)
            except Exception:
                logger.exception(
                    f"Could not schedule the automatic snapshot schedule {schedule.id}."
                )
        return due_ids

    def _next_run_after(
        self, schedule: AutomaticSnapshotSchedule, now: datetime, min_interval: int
    ) -> Optional[datetime]:
        """
        The next run strictly after now. Missed runs aren't caught up. A schedule that
        was created before the minimum was raised is pushed to the first run at or
        after now plus the minimum.
        """

        next_run = self.calculate_next_run_at(schedule, from_time=now)
        earliest = now + timedelta(minutes=min_interval)
        if next_run is not None and next_run < earliest:
            if schedule.interval == PERIODIC_INTERVAL_MINUTE:
                return earliest
            return self.calculate_next_run_at(
                schedule, from_time=earliest - timedelta(minutes=1)
            )
        return next_run

    def get_application_ids_to_snapshot(self, schedule_id: int) -> List[int]:
        """
        :return: The ids of the applications a run of the schedule has to snapshot,
            without the ones that keep no snapshots.
        """

        schedule = (
            AutomaticSnapshotSchedule.objects.filter(id=schedule_id)
            .select_related("workspace")
            .first()
        )
        if schedule is None or not schedule.enabled:
            return []
        quota_handler = SnapshotQuotaHandler()
        return [
            application.id
            for application in self.get_covered_applications(schedule).select_related(
                "workspace"
            )
            if quota_handler.get_effective_max_snapshots(application) != 0
        ]

    def _get_snapshot_name(
        self, application: Application, schedule: AutomaticSnapshotSchedule
    ) -> str:
        from zoneinfo import ZoneInfo

        local_now = django_timezone.now().astimezone(ZoneInfo(schedule.timezone))
        base = f"Automatic snapshot {local_now.strftime('%Y-%m-%d %H:%M')}"
        existing = set(
            Snapshot.objects.filter(
                snapshot_from_application=application, name__startswith=base
            ).values_list("name", flat=True)
        )
        name, number = base, 1
        while name in existing:
            number += 1
            name = f"{base} ({number})"
        return name

    def create_snapshot(self, schedule_id: int, application_id: int) -> None:
        """
        Creates the automatic snapshot of one application for a run of the schedule
        and records how it went. Nothing is done when the schedule or application is
        gone, or when the application isn't covered by the schedule anymore.
        """

        schedule = (
            AutomaticSnapshotSchedule.objects.filter(id=schedule_id)
            .select_related("workspace")
            .first()
        )
        if schedule is None or not schedule.enabled or schedule.workspace.trashed:
            return
        application = (
            self.get_covered_applications(schedule)
            .filter(id=application_id)
            .select_related("workspace")
            .first()
        )
        if application is None:
            return

        snapshot_handler = SnapshotHandler()
        name = self._get_snapshot_name(application, schedule)
        try:
            snapshot = snapshot_handler.create_automatic(application, name)
        except (SnapshotIsBeingCreated, MaxSnapshotsIsZero):
            return
        except DatabaseSnapshotMaxLocksExceededException as exc:
            self.record_last_run(schedule, application, exc.message)
            return
        except (MaximumSnapshotsReached, MaxSnapshotsFullOfProtected):
            self.record_last_run(schedule, application, ERROR_NO_ROOM)
            return
        except ApplicationOperationNotSupported:
            self.record_last_run(schedule, application, ERROR_NOT_SUPPORTED)
            return
        except Exception:
            logger.exception(
                f"Could not create the automatic snapshot of application "
                f"{application.id}."
            )
            self.record_last_run(schedule, application, ERROR_GENERIC)
            return

        application_type = application_type_registry.get_by_model(
            application.specific_class
        )
        try:
            with application_type.export_safe_transaction_context(application.specific):
                snapshot_handler.perform_create(snapshot, Progress(100))
        except DatabaseSnapshotMaxLocksExceededException as exc:
            Snapshot.objects.filter(id=snapshot.id).delete()
            self.record_last_run(schedule, application, exc.message)
            return
        except Exception:
            logger.exception(
                f"Could not create the automatic snapshot of application "
                f"{application.id}."
            )
            Snapshot.objects.filter(id=snapshot.id).delete()
            self.record_last_run(schedule, application, ERROR_GENERIC)
            return

        try:
            snapshot_handler.rotate_after_create(application.id)
        except Exception:
            logger.exception(
                f"Could not rotate the snapshots of application {application.id}."
            )

        error = ""
        if Snapshot.objects.filter(id=snapshot.id, mark_for_deletion=True).exists() or (
            not Snapshot.objects.filter(id=snapshot.id).exists()
        ):
            error = ERROR_DELETED_RIGHT_AWAY
        self.record_last_run(schedule, application, error)

    def record_last_run(
        self,
        schedule: AutomaticSnapshotSchedule,
        application: Application,
        error: str = "",
    ) -> AutomaticSnapshotLastRun:
        """
        Stores the outcome of the latest run of the application. The admins of the
        workspace are notified when the error is new: an identical failure is only
        reported once and a success resets it.
        """

        from .notification_types import AutomaticSnapshotFailedNotificationType

        previous = AutomaticSnapshotLastRun.objects.filter(
            application=application
        ).first()
        previous_error = previous.error if previous else ""
        last_run, _ = AutomaticSnapshotLastRun.objects.update_or_create(
            application=application,
            defaults={
                "schedule": schedule,
                "finished_at": datetime.now(tz=timezone.utc),
                "error": error,
            },
        )
        if error and error != previous_error:
            try:
                AutomaticSnapshotFailedNotificationType.notify_admins(
                    application.workspace, schedule.id, application, error
                )
            except Exception:
                logger.exception("Could not send the automatic snapshot notification.")
        return last_run


def get_schedule_or_raise(
    workspace: Workspace, application: Optional[Application]
) -> AutomaticSnapshotSchedule:
    handler = AutomaticSnapshotScheduleHandler()
    schedule = (
        handler.get_application_schedule(application)
        if application is not None
        else handler.get_workspace_default(workspace)
    )
    if schedule is None:
        raise AutomaticSnapshotScheduleDoesNotExist()
    return schedule
