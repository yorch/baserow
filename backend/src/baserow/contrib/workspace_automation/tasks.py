# The tasks live in the feature packages, they're imported here so that Celery's
# autodiscovery registers them.
from .snapshots.tasks import (  # noqa: F401
    check_automatic_snapshots_due,
    create_automatic_snapshot,
    queue_automatic_snapshots,
)
