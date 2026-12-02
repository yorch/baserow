class AutomaticSnapshotScheduleDoesNotExist(Exception):
    """Raised when the automatic snapshot schedule doesn't exist."""


class AutomaticSnapshotScheduleAlreadyExists(Exception):
    """Raised when the application or workspace already has a schedule."""


class AutomaticSnapshotScheduleIntervalTooShort(Exception):
    """Raised when a schedule would run more often than the minimum interval."""

    def __init__(self, min_interval_minutes: int, *args, **kwargs):
        self.min_interval_minutes = min_interval_minutes
        super().__init__(
            f"Automatic snapshots can't run more often than every "
            f"{min_interval_minutes} minutes.",
            *args,
            **kwargs,
        )


class AutomaticSnapshotScheduleInvalid(Exception):
    """Raised when a value of the schedule is out of range."""

    def __init__(self, message: str, *args, **kwargs):
        self.message = message
        super().__init__(message, *args, **kwargs)
