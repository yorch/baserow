from rest_framework.status import HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND

ERROR_KANBAN_DOES_NOT_EXIST = (
    "ERROR_KANBAN_DOES_NOT_EXIST",
    HTTP_404_NOT_FOUND,
    "The requested kanban view does not exist.",
)

ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD = (
    "ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD",
    HTTP_400_BAD_REQUEST,
    "The requested kanban view does not have a single select option field.",
)

ERROR_KANBAN_VIEW_FIELD_DOES_NOT_BELONG_TO_SAME_TABLE = (
    "ERROR_KANBAN_VIEW_FIELD_DOES_NOT_BELONG_TO_SAME_TABLE",
    HTTP_400_BAD_REQUEST,
    "The provided single select field does not belong to the same table.",
)

ERROR_INVALID_SELECT_OPTION_PARAMETER = (
    "ERROR_INVALID_SELECT_OPTION_PARAMETER",
    HTTP_400_BAD_REQUEST,
    "The provided select option parameter {e.name} is invalid. The following "
    "structure is expected ?select_option=id,limit,offset "
    "(e.g. ?select_option=1,2,3).",
)

ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD = (
    "ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD",
    HTTP_400_BAD_REQUEST,
    "The requested calendar view does not have a date field.",
)

ERROR_TIMELINE_DOES_NOT_EXIST = (
    "ERROR_TIMELINE_DOES_NOT_EXIST",
    HTTP_404_NOT_FOUND,
    "The requested timeline view does not exist.",
)

ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS = (
    "ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS",
    HTTP_400_BAD_REQUEST,
    "The requested timeline view does not have valid date settings. Please choose "
    "two valid date fields in the table that use the same settings for "
    "'include_time' and use the same timezone for all collaborators.",
)
