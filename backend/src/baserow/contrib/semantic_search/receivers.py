from django.dispatch import receiver

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.signals import (
    field_created,
    field_deleted,
    field_restored,
    field_updated,
)
from baserow.contrib.database.search.registries import search_data_updater_registry
from baserow.core.trash.signals import before_permanently_deleted, permanently_deleted

from .handler import SemanticSearchHandler
from .models import SemanticSearchField
from .vector_table import drop_vector_table_if_exists


def _get_updater():
    return search_data_updater_registry.get("semantic_search")


def _mark_fields_for_deletion(table, field_ids=None, row_ids=None):
    """
    Marks the vectors of the fields of the table that have semantic search.

    :param table: The table of which something is permanently deleted.
    :param field_ids: Only these fields, or None for all fields of the table.
    :param row_ids: Only these rows, or None for all rows.
    """

    workspace_id = table.database.workspace_id
    if workspace_id is None:
        return
    queryset = SemanticSearchField.objects.filter(field__table_id=table.id)
    if field_ids is not None:
        queryset = queryset.filter(field_id__in=field_ids)
    # The field of a trashed table or field isn't visible to the default manager of
    # the relation, but its setting still exists.
    enabled_field_ids = list(queryset.values_list("field_id", flat=True))
    if enabled_field_ids:
        _get_updater().mark_for_deletion(workspace_id, enabled_field_ids, row_ids)


@receiver(permanently_deleted, sender="workspace")
def workspace_permanently_deleted(sender, trash_item_id, **kwargs):
    """Drops the vector table of the workspace."""

    drop_vector_table_if_exists(trash_item_id)
    _get_updater().queue_model.objects_and_trash.filter(
        deletion_workspace_id=trash_item_id
    ).delete()


@receiver(before_permanently_deleted, sender="table")
def table_permanently_deleted(sender, trash_item, **kwargs):
    _mark_fields_for_deletion(trash_item)


@receiver(before_permanently_deleted, sender="field")
def field_permanently_deleted(sender, trash_item_id, trash_item, **kwargs):
    _mark_fields_for_deletion(trash_item.table, field_ids=[trash_item_id])


@receiver(before_permanently_deleted, sender="row")
def row_permanently_deleted(sender, trash_item, **kwargs):
    _mark_fields_for_deletion(trash_item.baserow_table, row_ids=[trash_item.id])


@receiver(before_permanently_deleted, sender="rows")
def rows_permanently_deleted(sender, trash_item, **kwargs):
    if trash_item.row_ids:
        _mark_fields_for_deletion(trash_item.table, row_ids=trash_item.row_ids)


def _refresh_dependants(field: Field, related_fields, user=None):
    fields = list(related_fields or [])
    # Without a user the field is one that changed because of another table.
    if user is None and field is not None:
        fields.append(field)
    if fields:
        SemanticSearchHandler.refresh_compatibility(fields)


@receiver(field_created)
def field_created_receiver(sender, field, related_fields=None, user=None, **kwargs):
    _refresh_dependants(None, related_fields)


@receiver(field_updated)
def field_updated_receiver(sender, field, related_fields=None, user=None, **kwargs):
    _refresh_dependants(field, related_fields, user)


@receiver(field_deleted)
def field_deleted_receiver(sender, field, related_fields=None, user=None, **kwargs):
    _refresh_dependants(None, related_fields)


@receiver(field_restored)
def field_restored_receiver(sender, field, related_fields=None, user=None, **kwargs):
    """
    Rows were created while the field was trashed, so everything is checked again.
    """

    field = field.specific
    if SemanticSearchHandler.is_enabled(field):
        if SemanticSearchHandler.is_compatible(field):
            SemanticSearchHandler.reindex(field)
        else:
            SemanticSearchHandler.refresh_compatibility([field])
    _refresh_dependants(None, related_fields)
