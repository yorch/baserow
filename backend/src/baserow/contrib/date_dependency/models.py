from datetime import timedelta

from django.db import models

from baserow.contrib.database.field_rules.models import FieldRule

from .constants import (
    BUFFER_TYPE_CHOICES,
    BUFFER_TYPE_FLEXIBLE,
    CONNECTION_END_TO_START,
    CONNECTION_TYPE_CHOICES,
    LINKROW_ROLE_CHOICES,
    LINKROW_ROLE_PREDECESSORS,
)


def _field_fk(help_text):
    return models.ForeignKey(
        "database.Field",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
        help_text=help_text,
    )


class DateDependency(FieldRule):
    """
    A table level rule that keeps a start date, an end date and a duration field in
    sync and, optionally, reschedules rows linked together via a self-referencing
    link row field.
    """

    start_date_field = _field_fk("The date field that holds the start of a row.")
    end_date_field = _field_fk("The date field that holds the end of a row.")
    duration_field = _field_fk("The duration field (format `d h`) of a row.")
    dependency_linkrow_field = _field_fk(
        "Optional self-referencing link row field that points to the dependencies."
    )
    dependency_linkrow_role = models.CharField(
        max_length=16,
        choices=LINKROW_ROLE_CHOICES,
        default=LINKROW_ROLE_PREDECESSORS,
        help_text="Tells if the link row field contains predecessors or successors.",
    )
    dependency_connection_type = models.CharField(
        max_length=16,
        choices=CONNECTION_TYPE_CHOICES,
        default=CONNECTION_END_TO_START,
        help_text="Only `end-to-start` is implemented.",
    )
    dependency_buffer_type = models.CharField(
        max_length=16,
        choices=BUFFER_TYPE_CHOICES,
        default=BUFFER_TYPE_FLEXIBLE,
        help_text="How rows are rescheduled. A rule created via the API is `fixed`.",
    )
    dependency_buffer = models.DurationField(
        default=timedelta(0),
        help_text="The minimum gap between a predecessor and its successor.",
    )
    include_weekends = models.BooleanField(
        default=True,
        help_text="Only calendar days are implemented, so this is always true.",
    )

    def to_dict(self) -> dict:
        data = super().to_dict()
        data.update(
            {
                "start_date_field_id": self.start_date_field_id,
                "end_date_field_id": self.end_date_field_id,
                "duration_field_id": self.duration_field_id,
                "dependency_linkrow_field_id": self.dependency_linkrow_field_id,
                "dependency_linkrow_role": self.dependency_linkrow_role,
                "dependency_connection_type": self.dependency_connection_type,
                "dependency_buffer_type": self.dependency_buffer_type,
                # Exported as total seconds, converted back on import.
                "dependency_buffer": self.dependency_buffer.total_seconds(),
                "include_weekends": self.include_weekends,
            }
        )
        return data
