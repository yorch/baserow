import zipfile
from io import BytesIO

from django.core.files.base import ContentFile

import pytest

from baserow.contrib.database.export.exceptions import ExportJobCanceledException
from baserow.contrib.database.export.models import (
    EXPORT_JOB_FINISHED_STATUS,
    ExportJob,
)
from baserow.contrib.database.rows.handler import RowHandler


def create_stored_user_file(data_fixture, storage, content: bytes, name: str):
    user_file = data_fixture.create_user_file(
        original_name=name, unique=name.split(".")[0], size=len(content)
    )
    storage.save(f"user_files/{user_file.name}", ContentFile(content))
    return user_file


def file_value(user_file, visible_name):
    return {"name": user_file.name, "visible_name": visible_name}


def read_zip(content: bytes):
    with zipfile.ZipFile(BytesIO(content)) as archive:
        assert archive.testzip() is None
        return {name: archive.read(name) for name in archive.namelist()}


@pytest.fixture
def file_table(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, name="text", primary=True)
    files_1 = data_fixture.create_file_field(table=table, name="files 1", order=2)
    files_2 = data_fixture.create_file_field(table=table, name="files 2", order=3)
    view = data_fixture.create_grid_view(table=table)
    return user, table, view, text, files_1, files_2


@pytest.mark.django_db
def test_file_export_empty_table_is_an_empty_valid_zip(file_table, run_export):
    user, table, view, *_ = file_table

    job, content = run_export(table, view, user, {"exporter_type": "file"})

    assert job.state == EXPORT_JOB_FINISHED_STATUS
    assert job.progress_percentage == 100
    assert job.exported_file_name.endswith(".zip")
    assert read_zip(content) == {}


@pytest.mark.django_db
def test_file_export_table_without_files_is_an_empty_zip(file_table, run_export):
    user, table, view, text, *_ = file_table
    RowHandler().force_create_rows(user, table, [{text.db_column: "a"}, {}])

    job, content = run_export(table, view, user, {"exporter_type": "file"})

    assert job.state == EXPORT_JOB_FINISHED_STATUS
    assert read_zip(content) == {}


@pytest.mark.django_db
def test_file_export_flat_layout_uses_internal_names_and_dedupes(
    data_fixture, file_table, run_export, storage
):
    user, table, view, text, files_1, files_2 = file_table
    file_a = create_stored_user_file(data_fixture, storage, b"content a", "a.txt")
    file_b = create_stored_user_file(data_fixture, storage, b"content b", "b.txt")
    RowHandler().force_create_rows(
        user,
        table,
        [
            {
                text.db_column: "row 1",
                files_1.db_column: [file_value(file_a, "visible a.txt")],
                files_2.db_column: [file_value(file_b, "visible b.txt")],
            },
            # The same file is used again by another row and field.
            {files_1.db_column: [file_value(file_a, "other.txt")]},
            {files_2.db_column: [file_value(file_a, "other.txt")]},
        ],
    )

    job, content = run_export(
        table, view, user, {"exporter_type": "file", "organize_files": False}
    )

    assert job.state == EXPORT_JOB_FINISHED_STATUS
    members = read_zip(content)
    # Internal names, not the visible names, and every file exactly once.
    assert members == {file_a.name: b"content a", file_b.name: b"content b"}
    with zipfile.ZipFile(BytesIO(content)) as archive:
        assert len(archive.namelist()) == 2


@pytest.mark.django_db
def test_file_export_organized_by_row_id(data_fixture, file_table, run_export, storage):
    user, table, view, text, files_1, files_2 = file_table
    file_a = create_stored_user_file(data_fixture, storage, b"content a", "a.txt")
    file_b = create_stored_user_file(data_fixture, storage, b"content b", "b.txt")
    rows = (
        RowHandler()
        .force_create_rows(
            user,
            table,
            [
                {
                    files_1.db_column: [file_value(file_a, "a.txt")],
                    files_2.db_column: [file_value(file_b, "b.txt")],
                },
                {files_1.db_column: [file_value(file_a, "a.txt")]},
                {},
            ],
        )
        .created_rows
    )

    # Organizing the files is the default.
    job, content = run_export(table, view, user, {"exporter_type": "file"})

    assert job.state == EXPORT_JOB_FINISHED_STATUS
    assert read_zip(content) == {
        f"row_{rows[0].id}/{file_a.name}": b"content a",
        f"row_{rows[0].id}/{file_b.name}": b"content b",
        # A file used by several rows is stored once per row.
        f"row_{rows[1].id}/{file_a.name}": b"content a",
    }


@pytest.mark.django_db
def test_file_export_only_includes_selected_file_fields(
    data_fixture, file_table, run_export, storage
):
    user, table, view, text, files_1, files_2 = file_table
    file_a = create_stored_user_file(data_fixture, storage, b"content a", "a.txt")
    file_b = create_stored_user_file(data_fixture, storage, b"content b", "b.txt")
    RowHandler().force_create_rows(
        user,
        table,
        [
            {
                files_1.db_column: [file_value(file_a, "a.txt")],
                files_2.db_column: [file_value(file_b, "b.txt")],
            }
        ],
    )
    data_fixture.create_grid_view_field_option(view, files_2, hidden=True)

    _, content = run_export(
        table, view, user, {"exporter_type": "file", "organize_files": False}
    )
    assert list(read_zip(content)) == [file_a.name]

    # An explicit field selection can restrict the export too.
    _, content = run_export(
        table,
        view,
        user,
        {"exporter_type": "file", "organize_files": False, "fields": [text.id]},
    )
    assert read_zip(content) == {}


@pytest.mark.django_db
def test_file_export_primary_file_field_and_include_primary_option(
    data_fixture, run_export, storage
):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    primary = data_fixture.create_file_field(table=table, name="files", primary=True)
    view = data_fixture.create_grid_view(table=table)
    file_a = create_stored_user_file(data_fixture, storage, b"content a", "a.txt")
    RowHandler().force_create_rows(
        user, table, [{primary.db_column: [file_value(file_a, "a.txt")]}]
    )

    _, content = run_export(
        table, view, user, {"exporter_type": "file", "organize_files": False}
    )
    assert list(read_zip(content)) == [file_a.name]

    _, content = run_export(
        table,
        view,
        user,
        {
            "exporter_type": "file",
            "organize_files": False,
            "include_primary_field": False,
        },
    )
    assert read_zip(content) == {}


@pytest.mark.django_db
def test_file_export_of_a_missing_stored_file_fails_the_job(
    data_fixture, file_table, run_export
):
    user, table, view, text, files_1, files_2 = file_table
    missing = data_fixture.create_user_file(original_name="missing.txt")
    RowHandler().force_create_rows(
        user, table, [{files_1.db_column: [file_value(missing, "missing.txt")]}]
    )

    with pytest.raises(Exception):
        run_export(table, view, user, {"exporter_type": "file"})

    job = ExportJob.objects.get()
    assert job.state == "failed"
    assert job.error


@pytest.mark.django_db
def test_file_export_stops_when_the_job_is_cancelled(
    data_fixture, file_table, storage, monkeypatch
):
    from baserow.contrib.export_types.exporter_types import FileQuerysetSerializer

    class FakeJob:
        progress_percentage = 0

        def refresh_from_db(self):
            pass

        def is_cancelled_or_expired(self):
            return True

    class FakeWriter:
        job = FakeJob()

    with pytest.raises(ExportJobCanceledException):
        FileQuerysetSerializer._update_progress(FakeWriter(), 5, 10)

    class RunningJob(FakeJob):
        saved = False

        def is_cancelled_or_expired(self):
            return False

        def save(self):
            self.saved = True

    writer = FakeWriter()
    writer.job = RunningJob()
    FileQuerysetSerializer._update_progress(writer, 5, 10)
    # 15% for scanning the rows plus half of the remaining 85%.
    assert writer.job.progress_percentage == pytest.approx(57.5)
    assert writer.job.saved

    # Compressed chunks can be bigger than the original file sizes.
    FileQuerysetSerializer._update_progress(writer, 50, 10)
    assert writer.job.progress_percentage == 100
