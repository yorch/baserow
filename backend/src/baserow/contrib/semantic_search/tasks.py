from django.conf import settings

from celery_singleton import Singleton

from baserow.config.celery import app

_SOFT_TIME_LIMIT = settings.BASEROW_SEMANTIC_SEARCH_TASK_TIME_BUDGET_SECONDS + 120
_TIME_LIMIT = _SOFT_TIME_LIMIT + 30


@app.task(
    queue="export",
    base=Singleton,
    unique_on="table_id",
    raise_on_duplicate=True,
    lock_expiry=max(3600, _TIME_LIMIT),
    soft_time_limit=_SOFT_TIME_LIMIT,
    time_limit=_TIME_LIMIT,
)
def update_semantic_search_data(table_id: int):
    """
    Updates the vectors of the fields with semantic search of a table. It runs once
    per table at a time, and continues in a new task when its time budget is used.

    :param table_id: The table of which the pending updates are processed.
    """

    from baserow.contrib.database.search.registries import search_data_updater_registry

    search_data_updater_registry.get("semantic_search").update(table_id)
