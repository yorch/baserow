from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo

from django.db.models import Count, Q, QuerySet
from django.db.models.functions import TruncDate

from baserow.contrib.database.fields.models import Field, SingleSelectField
from baserow.contrib.database.fields.registries import field_type_registry

from .exceptions import CalendarViewHasNoDateField, KanbanViewHasNoSingleSelectField


@dataclass
class SelectOptionStackSettings:
    """
    The paging settings of one kanban stack. `option_id` is `None` for the stack of
    rows that don't have a value.
    """

    option_id: Optional[int]
    limit: int
    offset: int = 0


class KanbanHandler:
    @staticmethod
    def get_rows_grouped_by_single_select_field(
        single_select_field: Optional[SingleSelectField],
        queryset: QuerySet,
        default_limit: int,
        default_offset: int = 0,
        stack_settings: Optional[List[SelectOptionStackSettings]] = None,
    ) -> Dict[str, Dict[str, Any]]:
        """
        Groups the rows of the provided (already filtered, searched and sorted)
        queryset by the options of the single select field. The result is keyed by
        the option id as a string, and "null" for the rows without a value. Every
        stack has the total `count` of rows in the stack and the paged `results`.

        A constant number of queries is executed: one for the counts and one for the
        rows of all stacks together.

        :param single_select_field: The field that determines the stacks.
        :param queryset: The queryset to take the rows from.
        :param default_limit: The page size of the stacks without explicit settings.
        :param default_offset: The offset of the stacks without explicit settings.
        :param stack_settings: When provided, only these stacks are returned.
        :raises KanbanViewHasNoSingleSelectField: when no field is provided.
        """

        if single_select_field is None:
            raise KanbanViewHasNoSingleSelectField()

        db_column = single_select_field.db_column
        if stack_settings is None:
            option_ids = list(
                single_select_field.select_options.values_list("id", flat=True)
            )
            stack_settings = [
                SelectOptionStackSettings(None, default_limit, default_offset)
            ] + [
                SelectOptionStackSettings(option_id, default_limit, default_offset)
                for option_id in option_ids
            ]
        else:
            valid_ids = set(
                single_select_field.select_options.values_list("id", flat=True)
            )
            stack_settings = [
                s
                for s in stack_settings
                if s.option_id is None or s.option_id in valid_ids
            ]

        result: Dict[str, Dict[str, Any]] = {
            str(s.option_id) if s.option_id is not None else "null": {
                "count": 0,
                "results": [],
            }
            for s in stack_settings
        }
        if not stack_settings:
            return result

        # The counts of all the stacks in a single query.
        counts = {
            row[db_column]: row["count"]
            for row in queryset.order_by()
            .values(db_column)
            .annotate(count=Count("id"))
            .values(db_column, "count")
        }
        for s in stack_settings:
            key = str(s.option_id) if s.option_id is not None else "null"
            result[key]["count"] = counts.get(s.option_id, 0)

        # The rows of all the stacks in a single query. Every stack contributes with
        # a sub query that limits its own rows, the overall ordering of the queryset
        # is preserved, so that the rows can be split afterwards.
        stack_filter = Q()
        for s in stack_settings:
            if s.limit <= 0:
                continue
            if s.option_id is None:
                stack_q = Q(**{f"{db_column}__isnull": True})
            else:
                stack_q = Q(**{db_column: s.option_id})
            sub_query = queryset.filter(stack_q).values("id")[
                s.offset : s.offset + s.limit
            ]
            stack_filter |= Q(id__in=sub_query)

        if not stack_filter:
            return result

        rows = list(queryset.filter(stack_filter))
        for row in rows:
            option_id = getattr(row, f"{db_column}_id")
            key = str(option_id) if option_id is not None else "null"
            if key in result:
                result[key]["results"].append(row)
        return result


def _to_aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=dt_timezone.utc)
    return value


class CalendarHandler:
    @staticmethod
    def get_day_boundaries(
        date_field: Field,
        from_timestamp: datetime,
        to_timestamp: datetime,
        user_timezone: str = "UTC",
    ):
        """
        Splits the requested range on the local midnights of the calendar timezone.

        :return: A tuple containing the tzinfo and a list of
            `(day, start_datetime, end_datetime)` where `end_datetime` is exclusive.
        """

        specific = date_field.specific
        includes_time = bool(getattr(specific, "date_include_time", False))
        if includes_time:
            tz_name = getattr(specific, "date_force_timezone", None) or user_timezone
        else:
            tz_name = "UTC"
        tz = ZoneInfo(tz_name)

        from_ts = _to_aware_utc(from_timestamp)
        to_ts = _to_aware_utc(to_timestamp)

        if includes_time:
            start = from_ts.astimezone(tz)
            end = to_ts.astimezone(tz)
        else:
            # The `to` day is included for date only fields.
            start = datetime.combine(from_ts.date(), datetime.min.time(), tzinfo=tz)
            end = datetime.combine(
                to_ts.date() + timedelta(days=1), datetime.min.time(), tzinfo=tz
            )

        days = []
        current = start
        while current < end:
            next_midnight = datetime.combine(
                current.date() + timedelta(days=1), datetime.min.time(), tzinfo=tz
            )
            day_end = min(next_midnight, end)
            days.append((current.date(), current, day_end))
            current = next_midnight
        return tz, days

    @staticmethod
    def get_rows_grouped_by_date_field(
        date_field: Optional[Field],
        queryset: QuerySet,
        from_timestamp: datetime,
        to_timestamp: datetime,
        limit: int,
        offset: int = 0,
        user_timezone: str = "UTC",
    ) -> Dict[str, Dict[str, Any]]:
        """
        Groups the rows of the queryset by the day of the date field. Every day in the
        requested range appears in the result with its total `count` and the
        `results` of the requested page (limit and offset are applied per day).

        :raises CalendarViewHasNoDateField: when the field is missing or can't hold
            a date.
        """

        if date_field is None:
            raise CalendarViewHasNoDateField()
        specific = date_field.specific
        field_type = field_type_registry.get_by_model(specific)
        if not field_type.can_represent_date(specific):
            raise CalendarViewHasNoDateField()

        db_column = date_field.db_column
        tz, days = CalendarHandler.get_day_boundaries(
            date_field, from_timestamp, to_timestamp, user_timezone
        )
        result: Dict[str, Dict[str, Any]] = {
            d.isoformat(): {"count": 0, "results": []} for d, _, _ in days
        }
        if not days:
            return result

        includes_time = bool(getattr(specific, "date_include_time", False))

        def bound(value: datetime):
            # Date only fields are stored as plain dates.
            return value if includes_time else value.date()

        range_start, range_end = bound(days[0][1]), bound(days[-1][2])
        in_range = queryset.filter(
            **{f"{db_column}__gte": range_start, f"{db_column}__lt": range_end}
        )

        counts = (
            in_range.order_by()
            .annotate(
                _calendar_day=TruncDate(db_column, tzinfo=tz if includes_time else None)
            )
            .values("_calendar_day")
            .annotate(_calendar_count=Count("id"))
            .values_list("_calendar_day", "_calendar_count")
        )
        for day, count in counts:
            key = day.isoformat()
            if key in result:
                result[key]["count"] = count

        if limit <= 0:
            return result

        ordering = (db_column, "order", "id")
        day_filter = Q()
        for day, start, end in days:
            if result[day.isoformat()]["count"] == 0:
                continue
            sub_query = (
                in_range.filter(
                    **{
                        f"{db_column}__gte": bound(start),
                        f"{db_column}__lt": bound(end),
                    }
                )
                .order_by(*ordering)
                .values("id")[offset : offset + limit]
            )
            day_filter |= Q(id__in=sub_query)

        if not day_filter:
            return result

        rows_by_day = defaultdict(list)
        for row in in_range.filter(day_filter).order_by(*ordering):
            value = getattr(row, db_column)
            if isinstance(value, datetime):
                value = value.astimezone(tz).date()
            rows_by_day[value.isoformat()].append(row)
        for key, rows in rows_by_day.items():
            if key in result:
                result[key]["results"] = rows
        return result
