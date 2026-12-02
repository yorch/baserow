import os


def setup(settings):
    """
    Adds the settings of the workspace automation app to the Django settings.

    :param settings: The settings of Baserow, modified in place.
    """

    # The shortest time between two automatic snapshots of an application, in minutes.
    settings.BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_MIN_INTERVAL_MINUTES = max(
        1,
        int(
            os.getenv("BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_MIN_INTERVAL_MINUTES", 60)
        ),
    )
    # The Celery queue the automatic snapshots are created in.
    settings.BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_QUEUE_NAME = os.getenv(
        "BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_QUEUE_NAME", "export"
    )
