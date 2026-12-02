# The tasks live in the feature packages, they're imported here so that Celery's
# autodiscovery registers them.
from .scanner.tasks import check_data_scans_due, run_data_scan  # noqa: F401
from .snapshots.tasks import (  # noqa: F401
    check_automatic_snapshots_due,
    create_automatic_snapshot,
    queue_automatic_snapshots,
)
