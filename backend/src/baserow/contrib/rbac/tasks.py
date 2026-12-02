from baserow.config.celery import app


@app.task(bind=True)
def unsubscribe_subject_from_tables_currently_subscribed_to_task(
    self,
    subject_id: int,
    subject_type_name: str,
    scope_id: int,
    scope_type_name: str,
    workspace_id: int,
):
    """
    Removes the real time table subscriptions of the people included in the subject
    that lost access to the tables of the scope, after a role changed.
    """

    from baserow.contrib.database.table.tasks import (
        unsubscribe_subject_from_tables_currently_subscribed_to,
    )
    from baserow.core.registries import permission_manager_type_registry

    unsubscribe_subject_from_tables_currently_subscribed_to(
        subject_id,
        subject_type_name,
        scope_id,
        scope_type_name,
        workspace_id,
        permission_manager=permission_manager_type_registry.get("role"),
    )
