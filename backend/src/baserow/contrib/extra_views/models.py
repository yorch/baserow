import secrets
from urllib.parse import urljoin

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.urls import reverse

from baserow.contrib.database.fields.models import Field, FileField, SingleSelectField
from baserow.contrib.database.views.models import View
from baserow.core.mixins import HierarchicalModelMixin

from .constants import DEFAULT_TIMESCALE, TIMESCALE_CHOICES

# NOTE: the table names intentionally keep the `database_` prefix so that databases
# created by earlier Baserow versions keep working (use `migrate --fake-initial`).


def _field_options_manager(view_field_name: str):
    class FieldOptionsManager(models.Manager):
        """
        Hides the field options of trashed views and fields. The views and fields are
        not really deleted when they are trashed, so the field options must be
        filtered out here.
        """

        def get_queryset(self):
            trashed_q = Q(**{f"{view_field_name}__trashed": True}) | Q(
                field__trashed=True
            )
            return super().get_queryset().filter(~trashed_q)

    return FieldOptionsManager


class KanbanView(View):
    field_options = models.ManyToManyField(Field, through="KanbanViewFieldOptions")
    single_select_field = models.ForeignKey(
        SingleSelectField,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="kanban_view_single_select_field",
        help_text="The single select field whose options are used as stacks.",
    )
    card_cover_image_field = models.ForeignKey(
        FileField,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="kanban_view_card_cover_field",
        help_text="References a file field of which the first image must be shown as "
        "card cover image.",
    )

    class Meta:
        db_table = "database_kanbanview"


class KanbanViewFieldOptions(HierarchicalModelMixin, models.Model):
    objects = _field_options_manager("kanban_view")()
    objects_and_trash = models.Manager()

    kanban_view = models.ForeignKey(KanbanView, on_delete=models.CASCADE)
    field = models.ForeignKey(Field, on_delete=models.CASCADE)
    hidden = models.BooleanField(
        default=True,
        help_text="Whether or not the field should be hidden in the card.",
    )
    # A newly created field must always be last.
    order = models.SmallIntegerField(
        default=32767,
        help_text="The order that the field has in the card. Lower value is first.",
    )

    def get_parent(self):
        return self.kanban_view

    class Meta:
        db_table = "database_kanbanviewfieldoptions"
        ordering = ("order", "field_id")
        unique_together = ("kanban_view", "field")


class CalendarView(View):
    field_options = models.ManyToManyField(Field, through="CalendarViewFieldOptions")
    date_field = models.ForeignKey(
        Field,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="calendar_view_date_field",
        help_text="The date field used to place the rows in the calendar.",
    )
    ical_public = models.BooleanField(
        null=True,
        default=False,
        db_index=True,
        help_text="Indicates whether the iCal feed of the view is publicly "
        "accessible.",
    )
    ical_slug = models.SlugField(
        null=True,
        default=None,
        unique=True,
        db_index=True,
        help_text="The unique slug where the iCal feed can be accessed on.",
    )

    class Meta:
        db_table = "database_calendarview"

    @staticmethod
    def create_new_ical_slug() -> str:
        return secrets.token_urlsafe()

    @property
    def ical_feed_url(self):
        if not self.ical_slug:
            return None
        path = reverse(
            "api:database:views:calendar:ical_feed",
            kwargs={"ical_slug": self.ical_slug},
        )
        return urljoin(settings.PUBLIC_BACKEND_URL, path)


class CalendarViewFieldOptions(HierarchicalModelMixin, models.Model):
    objects = _field_options_manager("calendar_view")()
    objects_and_trash = models.Manager()

    calendar_view = models.ForeignKey(CalendarView, on_delete=models.CASCADE)
    field = models.ForeignKey(Field, on_delete=models.CASCADE)
    hidden = models.BooleanField(
        default=True,
        help_text="Whether or not the field should be hidden in the card.",
    )
    order = models.SmallIntegerField(
        default=32767,
        help_text="The order that the field has in the card. Lower value is first.",
    )

    def get_parent(self):
        return self.calendar_view

    class Meta:
        db_table = "database_calendarviewfieldoptions"
        ordering = ("order", "field_id")
        unique_together = ("calendar_view", "field")


class TimelineView(View):
    field_options = models.ManyToManyField(Field, through="TimelineViewFieldOptions")
    start_date_field = models.ForeignKey(
        Field,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="timeline_views_start_date_field",
        help_text="The date field that determines where the bar starts.",
    )
    end_date_field = models.ForeignKey(
        Field,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="timeline_views_end_date_field",
        help_text="The date field that determines where the bar ends.",
    )
    timescale = models.CharField(
        max_length=32,
        choices=TIMESCALE_CHOICES,
        default=DEFAULT_TIMESCALE,
        db_default=DEFAULT_TIMESCALE,
        help_text="The unit of the time axis.",
    )

    class Meta:
        db_table = "database_timelineview"


class TimelineViewFieldOptions(HierarchicalModelMixin, models.Model):
    objects = _field_options_manager("timeline_view")()
    objects_and_trash = models.Manager()

    timeline_view = models.ForeignKey(TimelineView, on_delete=models.CASCADE)
    field = models.ForeignKey(Field, on_delete=models.CASCADE)
    hidden = models.BooleanField(
        default=True,
        help_text="Whether or not the field should be hidden in the bar label.",
    )
    order = models.SmallIntegerField(
        default=32767,
        help_text="The order that the field has in the label. Lower value is first.",
    )

    def get_parent(self):
        return self.timeline_view

    class Meta:
        db_table = "database_timelineviewfieldoptions"
        ordering = ("order", "field_id")
        unique_together = ("timeline_view", "field")
