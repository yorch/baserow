"""
Reusable data sync property classes shared by the issue tracker data sync types. All
of them are immutable, which means that the user can't change the configuration of
the field that is created for them.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Optional

from django.utils.dateparse import parse_date, parse_datetime

from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.registries import DataSyncProperty
from baserow.contrib.database.data_sync.utils import compare_date
from baserow.contrib.database.fields.models import (
    DateField,
    LongTextField,
    NumberField,
    TextField,
    URLField,
)


def parse_iso_datetime(value: Any) -> Optional[datetime]:
    """
    Parses an ISO-8601 date or datetime string coming from a source.

    :raises SyncError: If the value can't be parsed.
    """

    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    text = str(value)
    # Python < 3.11 compatible handling of the Zulu suffix, harmless on newer ones.
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    # Some sources (e.g. Jira) use `+0000` instead of `+00:00`.
    if len(text) > 5 and text[-5] in "+-" and text[-3] != ":" and text[-4:].isdigit():
        text = f"{text[:-2]}:{text[-2:]}"
    try:
        parsed = parse_datetime(text)
        if parsed is None:
            parsed_date = parse_date(text)
            if parsed_date is not None:
                parsed = datetime(parsed_date.year, parsed_date.month, parsed_date.day)
    except ValueError:
        parsed = None
    if parsed is None:
        raise SyncError(f"The date {value} could not be parsed.")
    return parsed


def join_names(values, attribute: Optional[str] = None) -> str:
    """Joins a list of strings or dicts into a comma separated string."""

    if not values:
        return ""
    result = []
    for value in values:
        if isinstance(value, dict):
            value = value.get(attribute) if attribute else None
        if value not in (None, ""):
            result.append(str(value))
    return ", ".join(result)


def get_nested(data: Any, *path, default=None):
    """Safely walks a nested dict, returning `default` when anything is missing."""

    for key in path:
        if not isinstance(data, dict):
            return default
        data = data.get(key)
        if data is None:
            return default
    return data


class TextSyncProperty(DataSyncProperty):
    immutable_properties = True

    def to_baserow_field(self) -> TextField:
        return TextField(name=self.name)


class UniquePrimaryTextSyncProperty(TextSyncProperty):
    unique_primary = True


class RichLongTextSyncProperty(DataSyncProperty):
    immutable_properties = True

    def to_baserow_field(self) -> LongTextField:
        return LongTextField(name=self.name, long_text_enable_rich_text=True)


class URLSyncProperty(DataSyncProperty):
    immutable_properties = True

    def to_baserow_field(self) -> URLField:
        return URLField(name=self.name)


class NumberSyncProperty(DataSyncProperty):
    immutable_properties = True

    def to_baserow_field(self) -> NumberField:
        return NumberField(
            name=self.name, number_decimal_places=0, number_negative=False
        )

    def is_equal(self, baserow_row_value, data_sync_row_value) -> bool:
        if baserow_row_value is None or data_sync_row_value is None:
            return baserow_row_value is data_sync_row_value
        return Decimal(baserow_row_value) == Decimal(data_sync_row_value)


class UniquePrimaryNumberSyncProperty(NumberSyncProperty):
    unique_primary = True


class DateTimeSyncProperty(DataSyncProperty):
    immutable_properties = True

    def to_baserow_field(self) -> DateField:
        return DateField(
            name=self.name,
            date_format="ISO",
            date_include_time=True,
            date_time_format="24",
            date_show_tzinfo=True,
        )

    def is_equal(self, baserow_row_value, data_sync_row_value) -> bool:
        return compare_date(baserow_row_value, data_sync_row_value)


def to_decimal(value: Any) -> Optional[Decimal]:
    if value in (None, ""):
        return None
    try:
        return Decimal(str(value))
    except ArithmeticError:
        return None
