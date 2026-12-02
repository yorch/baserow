from baserow.contrib.integrations.core.constants import (
    PERIODIC_INTERVAL_DAY,
    PERIODIC_INTERVAL_HOUR,
    PERIODIC_INTERVAL_MINUTE,
    PERIODIC_INTERVAL_MONTH,
    PERIODIC_INTERVAL_WEEK,
)

# The length of each interval in minutes, used to enforce the minimum interval. For
# the MINUTE interval the length is the `minute` value of the schedule itself, and a
# month counts as its shortest length of 28 days.
INTERVAL_LENGTH_MINUTES = {
    PERIODIC_INTERVAL_HOUR: 60,
    PERIODIC_INTERVAL_DAY: 24 * 60,
    PERIODIC_INTERVAL_WEEK: 7 * 24 * 60,
    PERIODIC_INTERVAL_MONTH: 28 * 24 * 60,
}

MINUTE_INTERVAL = PERIODIC_INTERVAL_MINUTE

STATE_WORKSPACE_DEFAULT = "workspace_default"
STATE_OWN_SCHEDULE = "own_schedule"
STATE_OFF = "off"
SCHEDULE_STATES = [STATE_WORKSPACE_DEFAULT, STATE_OWN_SCHEDULE, STATE_OFF]

BULK_ACTION_APPLY = "apply"
BULK_ACTION_RESET = "reset"
BULK_ACTIONS = [BULK_ACTION_APPLY, BULK_ACTION_RESET]

# The most schedules due that are picked up by one check, the rest follow on the
# next one.
DUE_SCHEDULES_BATCH_SIZE = 500

MAX_BULK_APPLICATIONS = 200

# Stored on the last run of an application when something went wrong.
ERROR_NO_ROOM = "There is not enough room to create a new snapshot."
ERROR_NOT_SUPPORTED = "The application doesn't support snapshots."
ERROR_GENERIC = "Something went wrong while creating the snapshot."
ERROR_DELETED_RIGHT_AWAY = (
    "The new snapshot was deleted right after it was created, because the "
    "application's other snapshots were protected or its max snapshots was lowered "
    "in the meantime."
)
