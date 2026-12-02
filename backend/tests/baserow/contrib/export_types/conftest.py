from unittest.mock import patch

from django.core.files.storage import FileSystemStorage

import pytest

from baserow.contrib.database.export.handler import ExportHandler


@pytest.fixture
def storage(tmpdir):
    return FileSystemStorage(
        location=str(tmpdir), base_url="http://localhost:8000/media/"
    )


@pytest.fixture
def run_export(storage):
    """
    Returns a callable that creates and runs an export job synchronously against a
    temporary file system storage and returns the job and the bytes of the file.
    """

    def _run(table, view, user, options):
        options = {"export_charset": "utf-8", **options}
        with (
            patch("baserow.core.storage.get_default_storage", return_value=storage),
            patch(
                "baserow.contrib.export_types.exporter_types.get_default_storage",
                return_value=storage,
            ),
        ):
            handler = ExportHandler()
            job = handler.create_pending_export_job(user, table, view, options)
            handler.run_export_job(job)
            job.refresh_from_db()
            content = None
            if job.exported_file_name:
                with storage.open(
                    ExportHandler.export_file_path(job.exported_file_name)
                ) as f:
                    content = f.read()
        return job, content

    return _run
