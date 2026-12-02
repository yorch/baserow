import os


def setup(settings):
    """
    Adds the settings of the dashboard charts to the Django settings.

    :param settings: The settings of Baserow, modified in place.
    """

    # The most series, aggregated values, a grouped aggregate service can have.
    settings.BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_SERIES = int(
        os.getenv("BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_SERIES", 3)
    )

    # The most buckets a grouped aggregate service returns, the bucket that holds
    # the other values included.
    max_buckets = int(
        os.getenv("BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_AGG_BUCKETS", 10)
    )
    if max_buckets < 1:
        raise ValueError(
            "BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_AGG_BUCKETS must be at "
            "least 1."
        )
    settings.BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_AGG_BUCKETS = max_buckets
