import hashlib
import json
import time
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from django.conf import settings
from django.core.cache import cache
from django.db import transaction

from loguru import logger

from baserow.contrib.database.fields.models import Field
from baserow.contrib.database.search.registries import SearchDataUpdaterType
from baserow.contrib.database.table.models import Table
from baserow.core.embeddings import (
    EmbeddingsServiceError,
    get_embedder,
    vector_search_available,
)
from baserow.core.pgvector import DEFAULT_EMBEDDING_DIMENSIONS
from baserow.core.text_chunking import split_text

from .handler import SemanticSearchHandler
from .models import SemanticSearchField, SemanticSearchPendingUpdate
from .registries import semantic_search_field_type_registry
from .vector_table import (
    copy_vectors,
    create_vector_table_if_not_exists,
    delete_chunks,
    delete_chunks_of_missing_rows,
    get_stored_hashes,
    replace_chunks,
    vector_table_exists,
)

Status = SemanticSearchField.Status

ROW_BATCH_SIZE = 100
MIN_CHUNKS_PER_REQUEST = 64
MAX_FAILURES_BEFORE_ERROR = 3
RETRY_BASE_SECONDS = 60
RETRY_MAX_SECONDS = 900
UNAVAILABLE_FLAG_KEY = "semantic_search_was_unavailable"


def get_retry_cache_key(table_id: int) -> str:
    return f"semantic_search_retry_{table_id}"


def get_retry_delay(failures: int) -> int:
    """
    :param failures: The number of consecutive failures, starting at 1.
    :return: The seconds to wait before the next try, which doubles every time.
    """

    return min(RETRY_BASE_SECONDS * 2 ** (failures - 1), RETRY_MAX_SECONDS)


def chunk_texts(texts: Iterable[str]) -> list[str]:
    """
    :param texts: The texts of one cell.
    :return: The chunks to embed, at most the number a cell may have.
    """

    size = settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE
    overlap = settings.BASEROW_SEMANTIC_SEARCH_CHUNK_OVERLAP
    max_chunks = settings.BASEROW_SEMANTIC_SEARCH_MAX_CHUNKS_PER_CELL
    chunks = []
    for text in texts:
        for _, _, chunk in split_text(text, size, overlap):
            if not chunk.strip():
                continue
            chunks.append(chunk)
            if len(chunks) >= max_chunks:
                return chunks
    return chunks


def compute_content_hash(texts: list[str]) -> Optional[str]:
    """
    A hash that changes when the texts, or anything that decides how they are
    embedded, change. The embeddings service, the dimensions and the chunk settings
    are part of it, so that changing them indexes everything again.

    :param texts: The texts of a cell.
    :return: A 32 characters hash, or None when the cell has no text.
    """

    if not texts:
        return None
    payload = json.dumps(
        [
            settings.BASEROW_EMBEDDINGS_API_URL,
            DEFAULT_EMBEDDING_DIMENSIONS,
            settings.BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE,
            settings.BASEROW_SEMANTIC_SEARCH_CHUNK_OVERLAP,
            settings.BASEROW_SEMANTIC_SEARCH_MAX_CHUNKS_PER_CELL,
            texts,
        ],
        separators=(",", ":"),
    )
    return hashlib.md5(payload.encode(), usedforsecurity=False).hexdigest()  # nosec


class SemanticSearchDataUpdaterType(SearchDataUpdaterType):
    """
    Keeps the vectors of the cells of the fields with semantic search up to date.
    """

    type = "semantic_search"
    queue_model = SemanticSearchPendingUpdate
    reschedule_flag_key_prefix = "semantic_search_data_lock"
    full_field_batch_size = 1
    row_batch_size = ROW_BATCH_SIZE
    # A pass over all rows can take more than one run, so a cell can change after its
    # row was processed.
    full_field_updates_cover_row_updates = False
    atomic_batches = False

    def get_update_task(self):
        from .tasks import update_semantic_search_data

        return update_semantic_search_data

    def get_throttle_seconds(self) -> int:
        return 5

    def get_time_budget_seconds(self) -> int:
        return settings.BASEROW_SEMANTIC_SEARCH_TASK_TIME_BUDGET_SECONDS

    def should_queue(self) -> bool:
        return vector_search_available()

    # Queueing

    def get_queued_field_ids(
        self, table: Table, field_ids: list[int] | None
    ) -> list[int]:
        queryset = SemanticSearchField.objects.filter(
            field__table=table, field__trashed=False
        ).exclude(status=Status.INCOMPATIBLE)
        if field_ids is not None:
            queryset = queryset.filter(field_id__in=list(field_ids))
        return list(queryset.order_by("field_id").values_list("field_id", flat=True))

    def queue_pending_updates(
        self, field_ids: list[int], row_ids: list[int] | None = None, **values: Any
    ):
        if row_ids:
            super().queue_pending_updates(field_ids, row_ids, **values)
            return
        self._queue_full_field_updates(field_ids, **values)

    def _queue_full_field_updates(self, field_ids: list[int], **values: Any):
        """
        An update of all rows has no row id, which can't be unique in the database, so
        the queued update of the field is reused instead.
        """

        field_ids = sorted(set(field_ids))
        now = datetime.now(tz=timezone.utc)
        with transaction.atomic():
            # A field that is enabled again must not lose its vectors to a mark.
            self.queue_model.objects_and_trash.filter(
                field_id__in=field_ids, deletion_workspace_id__isnull=False
            ).exclude(row_id__isnull=True).delete()
            existing = {
                update.field_id: update
                for update in self.queue_model.objects_and_trash.select_for_update()
                .filter(field_id__in=field_ids, row_id__isnull=True)
                .order_by("id")
            }
            to_create = []
            for field_id in field_ids:
                update = existing.get(field_id)
                if update is None:
                    to_create.append(
                        self.queue_model(field_id=field_id, row_id=None, **values)
                    )
                    continue
                update.updated_on = now
                update.deletion_workspace_id = None
                update.processed_until_row_id = None
                for key, value in values.items():
                    setattr(update, key, value)
                update.save()
            if to_create:
                self.queue_model.objects.bulk_create(to_create)

    def mark_for_deletion(
        self,
        workspace_id: int,
        field_ids: list[int],
        row_ids: Optional[list[int]] = None,
    ):
        """
        Marks vectors for deletion, which the periodic check deletes. The marks are
        written when the transaction commits.

        :param workspace_id: The workspace of the vectors.
        :param field_ids: The fields of which the vectors are deleted.
        :param row_ids: The rows of which the vectors are deleted, or None for all
            rows of the fields.
        """

        field_ids = sorted(set(field_ids))

        def write_marks():
            now = datetime.now(tz=timezone.utc)
            if row_ids:
                self.queue_model.objects_and_trash.bulk_create(
                    [
                        self.queue_model(
                            field_id=field_id,
                            row_id=row_id,
                            deletion_workspace_id=workspace_id,
                            updated_on=now,
                        )
                        for field_id in field_ids
                        for row_id in sorted(set(row_ids))
                    ],
                    update_conflicts=True,
                    unique_fields=["field_id", "row_id"],
                    update_fields=["updated_on", "deletion_workspace_id"],
                    batch_size=1000,
                )
                return
            with transaction.atomic():
                # The mark of the field covers the rows.
                self.queue_model.objects_and_trash.filter(
                    field_id__in=field_ids, row_id__isnull=False
                ).delete()
                existing = {
                    update.field_id: update
                    for update in self.queue_model.objects_and_trash.select_for_update()
                    .filter(field_id__in=field_ids, row_id__isnull=True)
                    .order_by("id")
                }
                for field_id in field_ids:
                    update = existing.get(field_id)
                    if update is None:
                        update = self.queue_model(field_id=field_id, row_id=None)
                    update.deletion_workspace_id = workspace_id
                    update.updated_on = now
                    update.copy_vectors_from_field_id = None
                    update.processed_until_row_id = None
                    update.save()

        transaction.on_commit(write_marks)

    # Periodic checks

    def delete_data_marked_for_deletion(self):
        marks = self.queue_model.objects_and_trash.filter(
            deletion_workspace_id__isnull=False
        )
        workspace_ids = list(
            marks.order_by("deletion_workspace_id")
            .values_list("deletion_workspace_id", flat=True)
            .distinct()
        )
        for workspace_id in workspace_ids:
            try:
                with transaction.atomic():
                    self._delete_workspace_data(workspace_id)
            except Exception:  # noqa: BLE001
                logger.exception(
                    "Could not delete the semantic search data of workspace {}.",
                    workspace_id,
                )

    def _delete_workspace_data(self, workspace_id: int):
        started_at = datetime.now(tz=timezone.utc)
        marks = list(
            self.queue_model.objects_and_trash.filter(
                deletion_workspace_id=workspace_id, updated_on__lte=started_at
            ).values_list("id", "field_id", "row_id")
        )
        if not marks:
            return

        field_level = sorted(
            {field_id for _, field_id, row_id in marks if row_id is None}
        )
        rows_by_field: dict[int, list[int]] = {}
        for _, field_id, row_id in marks:
            if row_id is not None and field_id not in field_level:
                rows_by_field.setdefault(field_id, []).append(row_id)

        if vector_table_exists(workspace_id):
            delete_chunks(workspace_id, field_level)
            for field_id, row_ids in rows_by_field.items():
                for start in range(0, len(row_ids), 1000):
                    delete_chunks(
                        workspace_id, [field_id], row_ids[start : start + 1000]
                    )

        self.queue_model.objects_and_trash.filter(
            id__in=[mark_id for mark_id, _, _ in marks], updated_on__lte=started_at
        )._raw_delete(using=self.queue_model.objects_and_trash.db)

    def get_table_ids_with_pending_updates(self) -> list[int]:
        table_ids = set(super().get_table_ids_with_pending_updates())
        table_ids.update(self._catch_up_after_unavailable())
        return sorted(table_ids)

    def _catch_up_after_unavailable(self) -> list[int]:
        """
        Row changes aren't queued while this instance can't index. When it can again,
        all rows are checked once, which only embeds what changed.

        :return: The tables that got an update of all rows.
        """

        if not vector_search_available():
            cache.set(UNAVAILABLE_FLAG_KEY, True, timeout=None)
            return []
        if not cache.get(UNAVAILABLE_FLAG_KEY):
            return []

        settings_by_table: dict[int, list[int]] = {}
        for field_id, table_id in (
            SemanticSearchField.objects.filter(
                field__trashed=False,
                field__table__database__workspace_id__isnull=False,
            )
            .exclude(status=Status.INCOMPATIBLE)
            .values_list("field_id", "field__table_id")
        ):
            settings_by_table.setdefault(table_id, []).append(field_id)
        for field_ids in settings_by_table.values():
            self._queue_full_field_updates(field_ids)
        cache.delete(UNAVAILABLE_FLAG_KEY)
        return list(settings_by_table)

    # Processing

    def prepare(self, table: Table) -> bool:
        if table.database.workspace_id is None or not vector_search_available():
            return False
        state = cache.get(get_retry_cache_key(table.id))
        if state and time.time() < state.get("retry_after", 0):
            return False
        create_vector_table_if_not_exists(table.database.workspace_id)
        return True

    def get_retry_countdown(self, table: Table, exception: Exception) -> int | None:
        if not isinstance(exception, EmbeddingsServiceError):
            return None

        key = get_retry_cache_key(table.id)
        state = cache.get(key) or {"failures": 0}
        failures = state["failures"] + 1
        delay = get_retry_delay(failures)
        cache.set(
            key,
            {"failures": failures, "retry_after": time.time() + delay},
            timeout=delay + RETRY_MAX_SECONDS,
        )
        logger.warning(
            "Indexing semantic search of table {} failed {} time(s), retrying in {}s.",
            table.id,
            failures,
            delay,
        )
        if failures >= MAX_FAILURES_BEFORE_ERROR:
            self._set_pending_fields_status(table, Status.ERROR)
        return delay

    def process_pending_updates(
        self, table: Table, deadline: Optional[float] = None
    ) -> bool:
        completed = super().process_pending_updates(table, deadline)
        cache.delete(get_retry_cache_key(table.id))
        return completed

    def update(self, table_id: int):
        super().update(table_id)
        self._set_finished_fields_ready(table_id)

    def _set_pending_fields_status(self, table: Table, status: str):
        field_ids = list(
            self.queue_model.objects.filter(
                field_id__in=SemanticSearchField.objects.filter(
                    field__table=table
                ).values("field_id")
            )
            .values_list("field_id", flat=True)
            .distinct()
        )
        self._set_status(field_ids, status, only_from=[Status.INDEXING, Status.READY])

    def _set_finished_fields_ready(self, table_id: int):
        pending = self.queue_model.objects.values("field_id")
        field_ids = list(
            SemanticSearchField.objects.filter(field__table_id=table_id)
            .exclude(status__in=[Status.READY, Status.INCOMPATIBLE])
            .exclude(field_id__in=pending)
            .values_list("field_id", flat=True)
        )
        self._set_status(field_ids, Status.READY)

    def _set_status(
        self, field_ids: list[int], status: str, only_from: Optional[list[str]] = None
    ):
        if not field_ids:
            return
        settings_to_update = SemanticSearchField.objects.filter(
            field_id__in=field_ids
        ).select_related("field")
        if only_from is not None:
            settings_to_update = settings_to_update.filter(status__in=only_from)
        for setting in list(settings_to_update):
            SemanticSearchHandler.set_status(setting.field, status)

    def _get_enabled_field(self, field_id: int) -> Optional[Field]:
        """
        :return: The specific field if it still has semantic search, isn't trashed and
            its value is text, otherwise None.
        """

        setting = (
            SemanticSearchField.objects.filter(field_id=field_id, field__trashed=False)
            .exclude(status=Status.INCOMPATIBLE)
            .select_related("field")
            .first()
        )
        if setting is None:
            return None
        field = setting.field.specific
        if semantic_search_field_type_registry.get_for_field(field) is None:
            return None
        return field

    def process_full_field_updates(
        self,
        table: Table,
        updates: list[SemanticSearchPendingUpdate],
        check_timestamp: datetime,
        deadline: Optional[float],
    ) -> bool:
        for update in updates:
            if not self._process_full_field_update(
                table, update, check_timestamp, deadline
            ):
                return False
        return True

    def _process_full_field_update(
        self,
        table: Table,
        update: SemanticSearchPendingUpdate,
        check_timestamp: datetime,
        deadline: Optional[float],
    ) -> bool:
        field = self._get_enabled_field(update.field_id)
        if field is None:
            return True
        workspace_id = table.database.workspace_id
        semantic_search_type = semantic_search_field_type_registry.get_for_field(field)

        if update.copy_vectors_from_field_id:
            copy_vectors(workspace_id, update.copy_vectors_from_field_id, field.id)
            self.queue_model.objects.filter(id=update.id).update(
                copy_vectors_from_field_id=None
            )

        model = table.get_model()
        cursor_row_id = update.processed_until_row_id or 0
        while True:
            if deadline is not None and time.monotonic() > deadline:
                return False
            if self._get_enabled_field(field.id) is None:
                return True
            batch = list(
                semantic_search_type.get_values(
                    field,
                    model.objects_and_trash.filter(id__gt=cursor_row_id).order_by("id"),
                )[:ROW_BATCH_SIZE]
            )
            if not batch:
                break
            self._index_rows(workspace_id, field, semantic_search_type, dict(batch))
            cursor_row_id = batch[-1][0]
            # Not saved when the update was queued again meanwhile, because its rows
            # must all be processed again.
            self.queue_model.objects.filter(
                id=update.id, updated_on__lte=check_timestamp
            ).update(processed_until_row_id=cursor_row_id)

        delete_chunks_of_missing_rows(workspace_id, field.id, model._meta.db_table)
        return True

    def process_row_updates(
        self,
        table: Table,
        updates: list[SemanticSearchPendingUpdate],
        deadline: Optional[float],
    ) -> int:
        workspace_id = table.database.workspace_id
        row_ids_by_field: dict[int, list[int]] = {}
        for update in updates:
            row_ids_by_field.setdefault(update.field_id, []).append(update.row_id)

        processed = 0
        for field_id, row_ids in row_ids_by_field.items():
            if deadline is not None and time.monotonic() > deadline:
                return processed
            field = self._get_enabled_field(field_id)
            if field is not None:
                semantic_search_type = (
                    semantic_search_field_type_registry.get_for_field(field)
                )
                model = table.get_model()
                for start in range(0, len(row_ids), ROW_BATCH_SIZE):
                    batch_ids = row_ids[start : start + ROW_BATCH_SIZE]
                    values = dict.fromkeys(batch_ids)
                    values.update(
                        semantic_search_type.get_values(
                            field, model.objects_and_trash.filter(id__in=batch_ids)
                        )
                    )
                    self._index_rows(workspace_id, field, semantic_search_type, values)
            processed += len(row_ids)
        return processed

    def _index_rows(
        self,
        workspace_id: int,
        field: Field,
        semantic_search_type,
        values: dict[int, Any],
    ):
        """
        Embeds the cells that changed and stores their chunks.

        :param workspace_id: The workspace of the field.
        :param field: The field of the cells.
        :param semantic_search_type: Reads the texts of the values.
        :param values: The current value of every row, None when the row doesn't
            exist anymore.
        """

        texts_by_row = {
            row_id: (
                semantic_search_type.get_texts(field, value)
                if value is not None
                else []
            )
            for row_id, value in values.items()
        }
        hashes = {
            row_id: compute_content_hash(texts)
            for row_id, texts in texts_by_row.items()
        }
        stored = get_stored_hashes(workspace_id, field.id, values.keys())
        changed = [
            row_id
            for row_id, new_hash in hashes.items()
            if stored.get(row_id) != new_hash
        ]
        if not changed:
            return

        pending: list[tuple[int, int, str]] = []
        for row_id in changed:
            if hashes[row_id] is None:
                continue
            for chunk_index, chunk in enumerate(chunk_texts(texts_by_row[row_id])):
                pending.append((row_id, chunk_index, chunk))

        vectors = self._embed([chunk for _, _, chunk in pending])
        new_chunks = [
            (row_id, chunk_index, hashes[row_id], vector)
            for (row_id, chunk_index, _), vector in zip(pending, vectors)
        ]

        with transaction.atomic():
            # The lock makes a concurrent disable win: it deletes the setting, so
            # nothing is written for a field that doesn't have one anymore.
            still_enabled = (
                SemanticSearchField.objects.select_for_update(no_key=True)
                .filter(field_id=field.id)
                .exists()
            )
            if not still_enabled:
                return
            create_vector_table_if_not_exists(workspace_id)
            replace_chunks(workspace_id, field.id, changed, new_chunks)

    def _embed(self, chunks: list[str]) -> list[list[float]]:
        if not chunks:
            return []
        embedder = get_embedder(timeout=60)
        per_request = max(
            MIN_CHUNKS_PER_REQUEST, settings.BASEROW_EMBEDDINGS_TEXTS_PER_REQUEST
        )
        vectors: list[list[float]] = []
        for start in range(0, len(chunks), per_request):
            vectors.extend(embedder(chunks[start : start + per_request]))
        return vectors
