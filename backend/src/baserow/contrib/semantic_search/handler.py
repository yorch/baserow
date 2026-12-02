from typing import Iterable, Optional

from django.db import transaction
from django.db.models import QuerySet

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.database.search.registries import search_data_updater_registry
from baserow.core.embeddings import vector_search_available
from baserow.ws.registries import page_registry

from .exceptions import SemanticSearchNotAvailable, SemanticSearchNotSupported
from .models import SemanticSearchField
from .ranking import SemanticMatch
from .registries import semantic_search_field_type_registry

STATUS_UNAVAILABLE = "unavailable"
STATUS_UPDATED_MESSAGE_TYPE = "semantic_search_field_status_updated"

Status = SemanticSearchField.Status


def _cache_setting(field: Field, setting: Optional[SemanticSearchField]):
    """
    Remembers the setting on the instance, so that serializing the field right after
    it changed doesn't use a stale answer.
    """

    Field._meta.get_field("semantic_search").set_cached_value(field, setting)
    # The specific instance is the one that's usually serialized, and the base
    # instance of a specific field has its own cache.
    base = getattr(field, "field_ptr", None)
    if base is not None:
        Field._meta.get_field("semantic_search").set_cached_value(base, setting)


def _get_updater():
    return search_data_updater_registry.get("semantic_search")


class SemanticSearchHandler:
    @staticmethod
    def is_available() -> bool:
        """
        :return: Whether pgvector and the embeddings service are available.
        """

        return vector_search_available()

    @staticmethod
    def get_setting(field: Field) -> Optional[SemanticSearchField]:
        """
        :param field: The field of which the setting is returned.
        :return: The setting if semantic search is enabled for the field. It uses
            the setting that was already fetched with the field.
        """

        # Fields that aren't stored yet, like the ones of an import that still
        # carry the identifier of the source, can't have a setting.
        if field._state.adding or not isinstance(field.pk, int):
            return None

        try:
            return field.semantic_search
        except (SemanticSearchField.DoesNotExist, AttributeError):
            # The AttributeError is for models like the AI field, whose own
            # `__getattr__` replaces the `RelatedObjectDoesNotExist` of a missing
            # setting.
            return None

    @staticmethod
    def refresh_setting(field: Field) -> Optional[SemanticSearchField]:
        """
        :param field: The field of which the setting is fetched again.
        :return: The setting from the database, because the one that was fetched with
            the field can be outdated after a change of another field.
        """

        setting = SemanticSearchField.objects.filter(field_id=field.id).first()
        _cache_setting(field, setting)
        return setting

    @classmethod
    def is_enabled(cls, field: Field) -> bool:
        return cls.get_setting(field) is not None

    @classmethod
    def get_status(cls, field: Field) -> Optional[str]:
        """
        :param field: The field of which the status is returned.
        :return: None when semantic search is disabled, `unavailable` when this
            instance can't index, otherwise the stored status.
        """

        setting = cls.get_setting(field)
        if setting is None:
            return None
        if not cls.is_available():
            return STATUS_UNAVAILABLE
        return setting.status

    @staticmethod
    def is_compatible(field: Field) -> bool:
        """
        :param field: The field to check.
        :return: Whether the value of the field is text that can be indexed.
        """

        return semantic_search_field_type_registry.get_for_field(field) is not None

    @staticmethod
    def get_workspace_id(field: Field) -> Optional[int]:
        return field.table.database.workspace_id

    @classmethod
    def broadcast_status(cls, field: Field, status: str):
        """
        Tells the people looking at the table that the status of the field changed.
        Nothing is sent when this instance can't index, because the status isn't
        shown then.

        :param field: The field of which the status changed.
        :param status: The new stored status.
        """

        if not cls.is_available():
            return

        payload = {
            "type": STATUS_UPDATED_MESSAGE_TYPE,
            "field_id": field.id,
            "semantic_search_status": status,
        }
        table_id = field.table_id
        transaction.on_commit(
            lambda: page_registry.get("table").broadcast(payload, table_id=table_id)
        )

    @classmethod
    def enable(
        cls,
        field: Field,
        copy_vectors_from_field_id: Optional[int] = None,
        start_indexing: bool = True,
    ) -> SemanticSearchField:
        """
        Enables semantic search for the field and indexes its values in the
        background.

        :param field: The field to enable it for.
        :param copy_vectors_from_field_id: A field of which the vectors are reused,
            for a duplicate of a field.
        :param start_indexing: Whether the values are indexed. It's False while a
            field is imported, because its rows aren't imported yet.
        :raises SemanticSearchNotAvailable: When this instance can't index.
        :raises SemanticSearchNotSupported: When the field isn't text.
        :return: The setting of the field.
        """

        if not cls.is_available():
            raise SemanticSearchNotAvailable()

        field = field.specific
        if not cls.is_compatible(field):
            raise SemanticSearchNotSupported(
                field_type_registry.get_by_model(field).type
            )

        setting, created = SemanticSearchField.objects.get_or_create(field_id=field.id)
        if not created and setting.status != Status.INDEXING:
            setting.status = Status.INDEXING
            setting.save(update_fields=["status"])
        _cache_setting(field, setting)

        if start_indexing:
            cls.queue_full_update(field, copy_vectors_from_field_id)
        return setting

    @classmethod
    def create_setting(cls, field: Field, status: str = Status.INDEXING):
        """
        Remembers that semantic search is enabled without checking whether it can be
        used or starting to index, for the import of a field.

        :param field: The field to enable it for.
        :param status: The stored status.
        :return: The setting of the field.
        """

        setting, _ = SemanticSearchField.objects.update_or_create(
            field_id=field.id, defaults={"status": status}
        )
        _cache_setting(field, setting)
        return setting

    @classmethod
    def queue_full_update(
        cls,
        field: Field,
        copy_vectors_from_field_id: Optional[int] = None,
        start_indexing: bool = True,
    ):
        """
        Queues the indexing of all rows of the field and starts it after the
        transaction. It does nothing for a field without a workspace, like one of a
        snapshot.

        :param field: The field of which the rows are indexed.
        :param copy_vectors_from_field_id: A field of which the vectors are reused.
        :param start_indexing: Whether the indexing is started, or only queued for the
            next time one starts.
        """

        workspace_id = cls.get_workspace_id(field)
        if workspace_id is None or not cls.is_available():
            return

        updater = _get_updater()
        values = {}
        if copy_vectors_from_field_id is not None:
            values["copy_vectors_from_field_id"] = copy_vectors_from_field_id
        updater.queue_pending_updates([field.id], None, **values)
        cls.broadcast_status(field, Status.INDEXING)
        if start_indexing:
            table_id = field.table_id
            transaction.on_commit(lambda: updater.schedule(table_id))

    @classmethod
    def disable(cls, field: Field):
        """
        Disables semantic search for the field, and removes its vectors in the
        background.

        :param field: The field to disable it for.
        """

        deleted, _ = SemanticSearchField.objects.filter(field_id=field.id).delete()
        _cache_setting(field, None)
        if not deleted:
            return
        cls.delete_vectors(field)

    @classmethod
    def delete_vectors(cls, field: Field):
        """
        Removes the pending updates of the field and marks its vectors for deletion.

        :param field: The field of which the vectors aren't needed anymore.
        """

        workspace_id = cls.get_workspace_id(field)
        if workspace_id is None:
            return
        updater = _get_updater()
        updater.queue_model.objects.filter(field_id=field.id).delete()
        updater.mark_for_deletion(workspace_id, [field.id])

    @classmethod
    def set_status(cls, field: Field, status: str):
        """
        Stores the status of the field and tells the people looking at its table.

        :param field: The field of which the status changed.
        :param status: The new status.
        """

        updated = SemanticSearchField.objects.filter(field_id=field.id).update(
            status=status
        )
        if updated:
            cls.broadcast_status(field, status)

    @classmethod
    def reindex(cls, field: Field):
        """
        Indexes all rows of an enabled field again, for example because it's text
        again.

        :param field: The field to index.
        """

        setting = cls.refresh_setting(field)
        if setting is None:
            return
        if setting.status != Status.INDEXING:
            setting.status = Status.INDEXING
            setting.save(update_fields=["status"])
        cls.queue_full_update(field)

    @classmethod
    def mark_incompatible(cls, field: Field):
        """
        Keeps the setting of a field of which the value isn't text anymore, but
        removes its vectors.

        :param field: The field that isn't compatible anymore.
        """

        cls.set_status(field, Status.INCOMPATIBLE)
        cls.refresh_setting(field)
        cls.delete_vectors(field)

    @classmethod
    def refresh_compatibility(cls, fields: Iterable[Field]):
        """
        Checks the fields that have semantic search enabled, after something they
        depend on changed. A field of which the value isn't text anymore keeps its
        setting but loses its vectors, and it's indexed again once it's text.

        :param fields: The fields that might have changed.
        """

        for field in fields:
            if getattr(field, "trashed", False):
                continue
            field = field.specific
            setting = cls.refresh_setting(field)
            if setting is None:
                continue
            compatible = cls.is_compatible(field)
            if compatible and setting.status == Status.INCOMPATIBLE:
                cls.reindex(field)
            elif not compatible and setting.status != Status.INCOMPATIBLE:
                cls.mark_incompatible(field)

    @classmethod
    def get_fields_to_search(
        cls, table_id: int, field_ids: Optional[Iterable[int]] = None
    ) -> list[Field]:
        """
        :param table_id: The table of the fields.
        :param field_ids: Only these fields, or None for all fields of the table.
        :return: The not trashed fields that can be searched, in order of the table.
        """

        queryset = Field.objects.filter(
            table_id=table_id, semantic_search__isnull=False
        ).exclude(semantic_search__status=Status.INCOMPATIBLE)
        if field_ids is not None:
            queryset = queryset.filter(id__in=list(field_ids))
        return list(queryset.order_by("order", "id"))

    @classmethod
    def search(
        cls,
        fields: list[Field],
        query: str,
        queryset: QuerySet,
        limit: int,
        min_similarity: Optional[float] = None,
    ) -> list[SemanticMatch]:
        """
        Finds the rows that match the meaning, and the words, of the query.

        :param fields: The fields of one table to search in.
        :param query: The text to search for.
        :param queryset: The rows of the table that may be returned, which holds the
            filters and the permissions.
        :param limit: The most matches that are returned.
        :param min_similarity: Rows that are less similar are left out.
        :raises EmbeddingsServiceError: When the query can't be embedded.
        :return: The matches, best first.
        """

        from .search import search_rows

        return search_rows(fields, query, queryset, limit, min_similarity)
