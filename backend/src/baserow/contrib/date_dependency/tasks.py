from baserow.config.celery import app

from .constants import RECALCULATE_QUEUE


@app.task(queue=RECALCULATE_QUEUE)
def date_dependency_recalculate_rows(rule_id: int, table_id: int):
    """
    Recalculates the duration of the rows of a table after a date dependency rule has
    been created or changed. Does nothing if the rule is gone, disabled or invalid.
    """

    from .models import DateDependency
    from .recalculate import recalculate_table

    rule = (
        DateDependency.objects.filter(
            id=rule_id, table_id=table_id, table__trashed=False
        )
        .select_related("table", "table__database")
        .first()
    )
    if rule is None:
        return
    recalculate_table(rule)
