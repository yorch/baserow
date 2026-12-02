from unittest.mock import patch

import pytest

from baserow.contrib.semantic_search import updater as updater_module
from baserow.contrib.semantic_search.vector_table import clear_vector_table_cache
from baserow.core.pgvector import is_pgvector_enabled

AVAILABILITY_PATHS = [
    "baserow.contrib.semantic_search.handler.vector_search_available",
    "baserow.contrib.semantic_search.updater.vector_search_available",
    "baserow.contrib.semantic_search.service_types.vector_search_available",
    "baserow.contrib.semantic_search.settings_data.vector_search_available",
]


def pgvector_installed() -> bool:
    """Whether the extension can be created in the test database."""

    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("SELECT 1 FROM pg_available_extensions WHERE name = 'vector'")
        return cursor.fetchone() is not None


@pytest.fixture(autouse=True)
def reset_vector_table_cache():
    clear_vector_table_cache()
    yield
    clear_vector_table_cache()


@pytest.fixture
def semantic_search_available():
    """Pretends that pgvector and the embeddings service are available."""

    patches = [patch(path, return_value=True) for path in AVAILABILITY_PATHS]
    for started in patches:
        started.start()
    yield
    for started in patches:
        started.stop()


@pytest.fixture
def semantic_search_unavailable():
    patches = [patch(path, return_value=False) for path in AVAILABILITY_PATHS]
    for started in patches:
        started.start()
    yield
    for started in patches:
        started.stop()


class FakeVectorStore:
    """
    Replaces the vector table and the embeddings service, so that the indexing can be
    tested without pgvector. A vector is `[len(text), 1.0]`.
    """

    def __init__(self):
        # (field_id, row_id, chunk_index) -> (content_hash, vector, text)
        self.chunks = {}
        self.embedded = []
        self.fail = False
        self.table_created = False

    def get_stored_hashes(self, workspace_id, field_id, row_ids):
        return {
            row_id: self.chunks[(field_id, row_id, 0)][0]
            for row_id in row_ids
            if (field_id, row_id, 0) in self.chunks
        }

    def replace_chunks(self, workspace_id, field_id, row_ids, chunks):
        for key in [
            key for key in self.chunks if key[0] == field_id and key[1] in set(row_ids)
        ]:
            del self.chunks[key]
        for row_id, chunk_index, content_hash, vector in chunks:
            self.chunks[(field_id, row_id, chunk_index)] = (content_hash, vector)

    def copy_vectors(self, workspace_id, from_field_id, to_field_id):
        for (field_id, row_id, chunk_index), value in list(self.chunks.items()):
            if field_id == from_field_id:
                self.chunks.setdefault((to_field_id, row_id, chunk_index), value)

    def delete_chunks(self, workspace_id, field_ids, row_ids=None):
        for key in list(self.chunks):
            if key[0] in field_ids and (row_ids is None or key[1] in row_ids):
                del self.chunks[key]

    def delete_chunks_of_missing_rows(self, workspace_id, field_id, rows_table):
        from django.db import connection

        with connection.cursor() as cursor:
            cursor.execute(f'SELECT id FROM "{rows_table}"')  # noqa: S608
            existing = {row[0] for row in cursor.fetchall()}
        for key in list(self.chunks):
            if key[0] == field_id and key[1] not in existing:
                del self.chunks[key]

    def create_table(self, workspace_id):
        self.table_created = True

    def table_exists(self, workspace_id):
        return self.table_created

    def embed(self, texts):
        if self.fail:
            from baserow.core.embeddings import EmbeddingsServiceError

            raise EmbeddingsServiceError("The embeddings service is unavailable.")
        self.embedded.extend(texts)
        return [[float(len(text)), 1.0] for text in texts]

    def chunks_of(self, field_id):
        return {
            (row_id, chunk_index): value
            for (fid, row_id, chunk_index), value in self.chunks.items()
            if fid == field_id
        }


@pytest.fixture
def fake_vectors(semantic_search_available):
    store = FakeVectorStore()

    class FakeEmbedder:
        def __call__(self, texts):
            return store.embed(texts)

    replacements = {
        "get_stored_hashes": store.get_stored_hashes,
        "replace_chunks": store.replace_chunks,
        "copy_vectors": store.copy_vectors,
        "delete_chunks": store.delete_chunks,
        "delete_chunks_of_missing_rows": store.delete_chunks_of_missing_rows,
        "create_vector_table_if_not_exists": store.create_table,
        "vector_table_exists": store.table_exists,
    }
    patches = [
        patch.object(updater_module, name, replacement)
        for name, replacement in replacements.items()
    ]
    patches.append(
        patch.object(updater_module, "get_embedder", lambda timeout=5: FakeEmbedder())
    )
    for started in patches:
        started.start()
    yield store
    for started in patches:
        started.stop()


@pytest.fixture
def pgvector_database(django_db_setup, django_db_blocker):
    """
    Enables the pgvector extension, or skips the test when PostgreSQL doesn't have it.
    """

    with django_db_blocker.unblock():
        if not pgvector_installed():
            pytest.skip("pgvector extension: not available")
        from baserow.core.pgvector import try_enable_pgvector

        if not try_enable_pgvector():
            pytest.skip("pgvector extension: not available")
        is_pgvector_enabled.cache_clear()
    yield
