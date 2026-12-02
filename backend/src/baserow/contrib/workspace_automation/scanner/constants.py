from datetime import timedelta

SCAN_TYPE_PATTERN = "pattern"
SCAN_TYPE_LIST_OF_VALUES = "list_of_values"
SCAN_TYPE_LIST_TABLE = "list_table"
SCAN_TYPES = [SCAN_TYPE_PATTERN, SCAN_TYPE_LIST_OF_VALUES, SCAN_TYPE_LIST_TABLE]
SCAN_TYPE_CHOICES = [(scan_type, scan_type) for scan_type in SCAN_TYPES]

FREQUENCY_MANUAL = "manual"
FREQUENCY_HOURLY = "hourly"
FREQUENCY_DAILY = "daily"
FREQUENCY_WEEKLY = "weekly"
FREQUENCIES = [
    FREQUENCY_MANUAL,
    FREQUENCY_HOURLY,
    FREQUENCY_DAILY,
    FREQUENCY_WEEKLY,
]
FREQUENCY_CHOICES = [(frequency, frequency) for frequency in FREQUENCIES]
FREQUENCY_INTERVALS = {
    FREQUENCY_HOURLY: timedelta(hours=1),
    FREQUENCY_DAILY: timedelta(days=1),
    FREQUENCY_WEEKLY: timedelta(days=7),
}

PATTERN_MAX_LENGTH = 100

# The types of the fields that can be the source of the values of a scan.
SCANNABLE_FIELD_TYPES = [
    "text",
    "url",
    "email",
    "number",
    "autonumber",
    "phone_number",
    "uuid",
]

# A scan that has been running longer than this is considered to be dead.
SCAN_TIMEOUT = timedelta(hours=2)
SCAN_TIMEOUT_ERROR = "Scan timed out and was automatically reset"

# How many list values are searched at once.
LIST_VALUES_BATCH_SIZE = 100
# How many results are stored at once.
RESULTS_UPSERT_BATCH_SIZE = 500
# How many results are written to the CSV export at once.
EXPORT_PAGE_SIZE = 2000

EXPORT_JOB_TYPE = "data_scan_result_export"
EXPORT_CSV_HEADERS = [
    "Scan Name",
    "Workspace Name",
    "Database Name",
    "Table Name",
    "Field Name",
    "Row ID",
    "Matched Value",
    "First Identified On",
    "Last Identified On",
]
