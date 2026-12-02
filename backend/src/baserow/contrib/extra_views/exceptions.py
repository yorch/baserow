class KanbanViewDoesNotExist(Exception):
    """Raised when the requested kanban view does not exist."""


class KanbanViewHasNoSingleSelectField(Exception):
    """Raised when rows are requested from a kanban view without a select field."""


class KanbanViewFieldDoesNotBelongToSameTable(Exception):
    """Raised when the single select field belongs to another table."""


class InvalidSelectOptionParameter(Exception):
    """Raised when a `select_option` query parameter is malformed."""

    def __init__(self, name: str = "", *args, **kwargs):
        self.name = name
        super().__init__(*args, **kwargs)


class CalendarViewHasNoDateField(Exception):
    """Raised when the calendar view has no (valid) date field."""


class TimelineViewDoesNotExist(Exception):
    """Raised when the requested timeline view does not exist."""


class TimelineViewHasInvalidDateSettings(Exception):
    """Raised when the timeline date fields are missing or incompatible."""
