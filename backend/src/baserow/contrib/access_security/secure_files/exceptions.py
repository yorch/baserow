class SecureFileServeException(Exception):
    """
    Raised when a signed link can't be opened. The message says why for the logs, the
    API answers every case the same, so a visitor learns nothing about the file.
    """
