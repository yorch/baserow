from datetime import datetime
from typing import Callable, List, Optional
from urllib.parse import urljoin
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import QuerySet

from icalendar import Calendar, Event

from baserow.contrib.database.fields.registries import field_type_registry

from .exceptions import CalendarViewHasNoDateField
from .models import CalendarView


def make_dtstamp(updated_on: datetime, tz: ZoneInfo) -> datetime:
    """
    Converts the `updated_on` value of a row to an aware datetime in the timezone of
    the calendar. The `DTSTAMP` and `LAST-MODIFIED` properties of the events are
    built from it.
    """

    if updated_on.tzinfo is None:
        updated_on = updated_on.replace(tzinfo=ZoneInfo("UTC"))
    return updated_on.astimezone(tz)


def description_maker(row, field_objects: List[dict]) -> Callable[[], str]:
    """
    Returns a function building the human readable description of a row out of the
    provided field objects (the visible fields of the view, in order). The values
    are joined with " - ". Empty values are skipped.
    """

    def make() -> str:
        values = []
        for field_object in field_objects:
            value = field_object["type"].get_human_readable_value(
                getattr(row, field_object["name"]), field_object
            )
            if value is None or value == "":
                continue
            values.append(str(value))
        return " - ".join(values)

    return make


def get_row_url(view: CalendarView, row_id: int) -> str:
    table = view.table
    return urljoin(
        settings.PUBLIC_WEB_FRONTEND_URL,
        f"/database/{table.database_id}/table/{table.id}/{view.id}/row/{row_id}",
    )


def build_calendar(
    queryset: QuerySet,
    view: CalendarView,
    user_timezone: str = "UTC",
    limit: Optional[int] = None,
) -> Calendar:
    """
    Builds an iCalendar object of the rows of the queryset. One event is created per
    row that has a value in the date field of the view. Only the visible fields of the
    view end up in the summary and description of the events.

    :param queryset: The (already filtered and sorted) rows to export.
    :param view: The calendar view.
    :param user_timezone: The timezone used for date fields including time without a
        forced timezone.
    :param limit: The maximum number of events. `None` means unlimited.
    :raises CalendarViewHasNoDateField: if the view has no date field.
    """

    date_field = view.date_field
    if date_field is None:
        raise CalendarViewHasNoDateField()
    date_field = date_field.specific
    field_type = field_type_registry.get_by_model(date_field)
    if not field_type.can_represent_date(date_field):
        raise CalendarViewHasNoDateField()

    include_time = bool(getattr(date_field, "date_include_time", False))
    forced_tz = getattr(date_field, "date_force_timezone", None)
    tz_name = (forced_tz if include_time and forced_tz else None) or user_timezone
    tz = ZoneInfo(tz_name)

    model = queryset.model
    date_column = date_field.db_column
    field_objects = []
    for option in view.get_field_options(create_if_missing=True).filter(hidden=False):
        # Order is handled by the field options queryset ordering.
        if option.field_id in model._field_objects:
            field_objects.append(model._field_objects[option.field_id])

    calendar = Calendar()
    calendar.add("prodid", "-//Baserow//Calendar//EN")
    calendar.add("version", "2.0")
    calendar.add("x-wr-calname", view.name)
    calendar.add("name", view.name)
    calendar.add("x-wr-timezone", tz_name)

    queryset = queryset.filter(**{f"{date_column}__isnull": False})
    needed_columns = {"id", "updated_on", date_column}
    needed_columns.update(f["name"] for f in field_objects)
    # Only the columns used by the feed are fetched. Defer them using only() on the
    # concrete columns.
    queryset = queryset.only(*needed_columns)
    if limit is not None:
        queryset = queryset[:limit]

    for row in queryset:
        date_value = getattr(row, date_column)
        if date_value is None:
            continue

        description = description_maker(row, field_objects)()
        row_url = get_row_url(view, row.id)
        event = Event()
        event.add("uid", row_url)
        event.add("location", row_url)
        if include_time:
            event.add("dtstart", date_value.astimezone(tz))
        else:
            event.add(
                "dtstart",
                date_value.date() if isinstance(date_value, datetime) else date_value,
            )
        dtstamp = make_dtstamp(row.updated_on, tz)
        event.add("dtstamp", dtstamp)
        event.add("last-modified", dtstamp)
        event.add("summary", description)
        event.add("description", description)
        calendar.add_component(event)

    return calendar
