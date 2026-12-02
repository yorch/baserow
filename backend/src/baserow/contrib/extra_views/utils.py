from typing import Optional

from baserow.contrib.database.fields.exceptions import IncompatibleField
from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.registries import field_type_registry

from .exceptions import TimelineViewHasInvalidDateSettings


def date_fields_are_compatible(start: Field, end: Field) -> bool:
    """
    Two date fields can be combined in a timeline when they both do or do not include
    the time and, if the time is included, use the same forced timezone. The timezone
    is ignored for date only fields. This rule must be kept in sync with the
    frontend util `dateFieldsAreCompatible`.
    """

    start_include_time = bool(getattr(start, "date_include_time", False))
    end_include_time = bool(getattr(end, "date_include_time", False))
    if start_include_time != end_include_time:
        return False
    if start_include_time:
        return getattr(start, "date_force_timezone", None) == getattr(
            end, "date_force_timezone", None
        )
    return True


def raise_if_invalid_timeline_date_settings(view) -> None:
    """
    Makes sure the timeline view has two existing and compatible date fields.

    :raises TimelineViewHasInvalidDateSettings: if a field is missing or if the
        fields are not compatible with each other.
    :raises IncompatibleField: if a field isn't capable of representing a date.
    """

    start = view.start_date_field
    end = view.end_date_field
    if start is None or end is None:
        raise TimelineViewHasInvalidDateSettings(
            "The timeline view needs a start and end date field."
        )
    start, end = start.specific, end.specific
    for field in (start, end):
        field_type = field_type_registry.get_by_model(field)
        if not field_type.can_represent_date(field):
            raise IncompatibleField("The field cannot be used as a date field.")
    if not date_fields_are_compatible(start, end):
        raise TimelineViewHasInvalidDateSettings(
            "The start and end date fields are not compatible."
        )


def get_date_field_timezone_name(field: Field, default: Optional[str] = "UTC") -> str:
    """
    Returns the name of the timezone events of the date field must be expressed in.
    Date only fields always use UTC, fields including time use their forced timezone
    if any and fall back to the provided default otherwise.
    """

    specific = field.specific
    if getattr(specific, "date_include_time", False):
        return getattr(specific, "date_force_timezone", None) or default or "UTC"
    return "UTC"
