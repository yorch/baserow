class DataScanDoesNotExist(Exception):
    """Raised when the data scan doesn't exist."""


class DataScanAlreadyRunning(Exception):
    """Raised when a data scan is changed, deleted or started while it's running."""


class DataScanResultDoesNotExist(Exception):
    """Raised when the data scan result doesn't exist."""


class DataScanInvalid(Exception):
    """Raised when the values of a data scan are not consistent."""

    def __init__(self, field: str, message: str, *args, **kwargs):
        self.field = field
        self.message = message
        super().__init__(message, *args, **kwargs)
