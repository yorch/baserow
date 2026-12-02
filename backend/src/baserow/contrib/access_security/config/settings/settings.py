import os

from baserow.contrib.access_security.secure_files.constants import (
    PERMISSION_DISABLED,
    PERMISSION_VALUES,
    SECURE_STORAGE_PATH,
)


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, default))
    except ValueError:
        return default
    return value if value > 0 else default


def setup(settings):
    """
    Adds the settings of the audit log and the secure file serve to the Django
    settings.

    :param settings: The settings of Baserow, modified in place.
    """

    # How often the old audit log entries are cleaned up, in minutes.
    settings.BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES = _positive_int(
        "BASEROW_ENTERPRISE_AUDIT_LOG_CLEANUP_INTERVAL_MINUTES", 1440
    )
    # How many days an audit log entry is kept.
    settings.BASEROW_ENTERPRISE_AUDIT_LOG_RETENTION_DAYS = _positive_int(
        "BASEROW_ENTERPRISE_AUDIT_LOG_RETENTION_DAYS", 365
    )

    serve_through_backend = bool(os.getenv("BASEROW_SERVE_FILES_THROUGH_BACKEND", ""))
    settings.BASEROW_SERVE_FILES_THROUGH_BACKEND = serve_through_backend
    if serve_through_backend:
        settings.STORAGES["default"]["BACKEND"] = SECURE_STORAGE_PATH

    permission = os.getenv(
        "BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION", PERMISSION_DISABLED
    ).upper()
    settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION = (
        permission if permission in PERMISSION_VALUES else PERMISSION_DISABLED
    )
    try:
        expire = int(os.getenv("BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS", 0))
    except ValueError:
        expire = 0
    # Zero or less means that the links never expire.
    settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS = (
        expire if expire > 0 else None
    )
