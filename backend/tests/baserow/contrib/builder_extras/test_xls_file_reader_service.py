import io
from datetime import date, datetime
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage

import pytest
from openpyxl import Workbook

from baserow.contrib.builder_extras.service_types import CoreXLSFileReaderServiceType
from baserow.core.services.exceptions import (
    ServiceImproperlyConfiguredDispatchException,
)
from baserow.core.user_files.handler import UserFileHandler
from baserow.test_utils.pytest_conftest import FakeDispatchContext

LEGACY_XLS = Path(__file__).parent / "legacy.xls"


def xlsx_bytes(sheets: dict[str, list[list]]) -> bytes:
    workbook = Workbook()
    workbook.remove(workbook.active)
    for name, rows in sheets.items():
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


@pytest.fixture
def service_type():
    return CoreXLSFileReaderServiceType()


def read(service_type, content, sheet=None, header=True):
    rows = service_type.read_rows(content, sheet)
    return service_type.rows_to_dicts(rows, header)


def test_xlsx_with_header_skips_empty_rows_and_pads(service_type):
    content = xlsx_bytes(
        {
            "S": [
                ["Name", " Age ", None],
                ["Ada", 36, "x"],
                [None, None, None],
                ["Bob"],
            ]
        }
    )
    assert read(service_type, content) == [
        {"Name": "Ada", "Age": "36", "column_3": "x"},
        {"Name": "Bob", "Age": "", "column_3": ""},
    ]


def test_xlsx_without_header_uses_widest_row(service_type):
    content = xlsx_bytes({"S": [["a", "b"], ["c", "d", "e"]]})
    assert read(service_type, content, header=False) == [
        {"column_1": "a", "column_2": "b", "column_3": ""},
        {"column_1": "c", "column_2": "d", "column_3": "e"},
    ]


def test_value_stringification(service_type):
    content = xlsx_bytes(
        {
            "S": [
                ["num", "float", "bool", "none", "date", "datetime"],
                [3.0, 2.5, True, None, date(2024, 1, 2), datetime(2024, 1, 2, 3, 4, 5)],
            ]
        }
    )
    [row] = read(service_type, content)
    assert row == {
        "num": "3",
        "float": "2.5",
        "bool": "true",
        "none": "",
        "date": "2024-01-02T00:00:00",
        "datetime": "2024-01-02T03:04:05",
    }


def test_sheet_selection(service_type):
    content = xlsx_bytes({"First": [["a"], ["1"]], "Second": [["b"], ["2"]]})
    assert read(service_type, content) == [{"a": "1"}]
    assert read(service_type, content, sheet="Second") == [{"b": "2"}]
    with pytest.raises(ServiceImproperlyConfiguredDispatchException) as exc:
        read(service_type, content, sheet="Nope")
    assert str(exc.value) == 'The sheet "Nope" does not exist.'


def test_formula_cells_use_cached_values(service_type):
    # openpyxl writes no cached value, so the formula cell reads as empty and the
    # fully empty row is skipped.
    content = xlsx_bytes({"S": [["a"], ["=1+1"]]})
    assert read(service_type, content) == []


def test_unreadable_files(service_type):
    with pytest.raises(ServiceImproperlyConfiguredDispatchException) as exc:
        service_type.read_rows(b"not an xlsx", None)
    assert str(exc.value).startswith("The XLSX file couldn't be read:")

    with pytest.raises(ServiceImproperlyConfiguredDispatchException) as exc:
        service_type.read_rows(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1garbage", None)
    assert str(exc.value).startswith("The XLS file couldn't be read:")


def test_legacy_xls(service_type):
    content = LEGACY_XLS.read_bytes()
    assert read(service_type, content) == [
        {"Name": "Ada", "Age": "36", "City": "London"},
        {"Name": "Bob", "Age": "40", "City": ""},
    ]
    with pytest.raises(ServiceImproperlyConfiguredDispatchException):
        read(service_type, content, sheet="missing")


@pytest.mark.django_db
def test_dispatch_data(data_fixture, monkeypatch, tmpdir):
    storage = FileSystemStorage(location=str(tmpdir), base_url="/media/")
    monkeypatch.setattr(
        "baserow.core.formula.service_file.get_default_storage", lambda: storage
    )
    user_file = data_fixture.create_user_file(original_name="data.xlsx")
    storage.save(
        UserFileHandler().user_file_path(user_file.name),
        ContentFile(xlsx_bytes({"Sheet": [["a", "b"], [1, 2]]})),
    )
    service = data_fixture.create_core_xls_file_reader_service(
        file="get('file')", sheet_name="'Sheet'"
    )

    result = service.get_type().dispatch(
        service,
        FakeDispatchContext(
            context={
                "file": {
                    "__file__": True,
                    "name": user_file.name,
                    "url": UserFileHandler().get_user_file_url(user_file),
                }
            }
        ),
    )
    assert result.data == {"results": [{"a": "1", "b": "2"}], "has_next_page": False}


@pytest.mark.django_db
def test_schema_and_errors(data_fixture):
    service = data_fixture.create_core_xls_file_reader_service(
        sample_data={"data": {"results": [{"a": "1"}]}}
    )
    service_type = service.get_type()
    schema = service_type.generate_schema(service)
    assert schema["title"] == f"XLSFileReader{service.id}Schema"
    assert service_type.get_configuration_errors(service) == {"file": "required"}
