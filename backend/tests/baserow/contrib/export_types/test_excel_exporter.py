from io import BytesIO

import pytest
from openpyxl import load_workbook

from baserow.contrib.database.rows.handler import RowHandler
from baserow.test_utils.helpers import (
    get_form_view_edit_row_url,
    setup_interesting_test_table,
)


def read_sheet(content: bytes):
    workbook = load_workbook(BytesIO(content))
    assert len(workbook.worksheets) == 1
    sheet = workbook.active
    return [
        ["" if cell is None else cell for cell in row]
        for row in sheet.iter_rows(values_only=True)
    ], sheet


@pytest.mark.django_db
def test_excel_export_of_every_field_type(data_fixture, run_export):
    table, user, row, blank_row, context = setup_interesting_test_table(
        data_fixture, user_kwargs={"email": "user@example.com"}
    )
    view = data_fixture.create_grid_view(table=table)

    job, content = run_export(table, view, user, {"exporter_type": "excel"})

    assert job.state == "finished"
    assert job.exported_file_name.endswith(".xlsx")
    rows, sheet = read_sheet(content)
    header, blank_values, values = rows
    actual_blank = dict(zip(header, blank_values))
    actual = dict(zip(header, values))
    url = "http://localhost:8000/media/user_files"
    collaborators = "User2 <user2@example.com>,User3 <user3@example.com>"
    nested_collaborators = f'"{collaborators}",User2 <user2@example.com>'
    # Value of the blank row and of the filled row for every field, all text.
    expected = {
        "id": ("1", "2"),
        "text": ("", "text"),
        "long_text": ("", "long_text"),
        "url": ("", "https://www.google.com"),
        "email": ("", "test@example.com"),
        "negative_int": ("", "-1"),
        "positive_int": ("", "1"),
        "negative_decimal": ("", "-1.2"),
        "positive_decimal": ("", "1.2"),
        "decimal_with_default": ("1.8", "1.8"),
        "rating": ("0", "3"),
        "boolean": ("False", "True"),
        "boolean_with_default": ("True", "True"),
        "datetime_us": ("", "02/01/2020 01:23"),
        "date_us": ("", "02/01/2020"),
        "datetime_eu": ("", "01/02/2020 01:23"),
        "date_eu": ("", "01/02/2020"),
        "datetime_eu_tzone_visible": ("", "01/02/2020 02:23"),
        "datetime_eu_tzone_hidden": ("", "01/02/2020 02:23"),
        "last_modified_datetime_us": ("01/02/2021 12:00", "01/02/2021 12:00"),
        "last_modified_date_us": ("01/02/2021", "01/02/2021"),
        "last_modified_datetime_eu": ("02/01/2021 12:00", "02/01/2021 12:00"),
        "last_modified_date_eu": ("02/01/2021", "02/01/2021"),
        "last_modified_datetime_eu_tzone": ("02/01/2021 13:00", "02/01/2021 13:00"),
        "created_on_datetime_us": ("01/02/2021 12:00", "01/02/2021 12:00"),
        "created_on_date_us": ("01/02/2021", "01/02/2021"),
        "created_on_datetime_eu": ("02/01/2021 12:00", "02/01/2021 12:00"),
        "created_on_date_eu": ("02/01/2021", "02/01/2021"),
        "created_on_datetime_eu_tzone": ("02/01/2021 13:00", "02/01/2021 13:00"),
        "last_modified_by": ("user@example.com", "user@example.com"),
        "created_by": ("user@example.com", "user@example.com"),
        "duration_hm": ("", "1:01"),
        "duration_hms": ("", "1:01:06"),
        "duration_hms_s": ("", "1:01:06.6"),
        "duration_hms_ss": ("", "1:01:06.66"),
        "duration_hms_sss": ("", "1:01:06.666"),
        "duration_dh": ("", "1d 1h"),
        "duration_dhm": ("", "1d 1:01"),
        "duration_dhms": ("", "1d 1:01:06"),
        "link_row": ("", "linked_row_1,linked_row_2,"),
        "self_link_row": ("", "unnamed row 1"),
        "link_row_without_related": ("", "linked_row_1,linked_row_2"),
        "decimal_link_row": ("", "1.234,-123.456,unnamed row 3"),
        "file_link_row": (
            "",
            f"name.txt ({url}/test_hash.txt),unnamed row 2",
        ),
        "multiple_collaborators_link_row": ("", nested_collaborators),
        "file": (
            "",
            f"a.txt ({url}/hashed_name.txt),b.txt ({url}/other_name.txt)",
        ),
        "single_select": ("", "A"),
        "single_select_with_default": ("BB", "BB"),
        "multiple_select": ("", "D,C,E"),
        "multiple_select_with_default": ("M-1,M-2", "M-1,M-2"),
        "multiple_collaborators": ("", collaborators),
        "phone_number": ("", "+4412345678"),
        "formula_text": ("test FORMULA", "test FORMULA"),
        "formula_int": ("1", "1"),
        "formula_bool": ("True", "True"),
        "formula_decimal": ("33.3333333333", "33.3333333333"),
        "formula_dateinterval": ("1d 0:00", "1d 0:00"),
        "formula_date": ("2020-01-01", "2020-01-01"),
        "formula_singleselect": ("", "A"),
        "formula_email": ("", "test@example.com"),
        "formula_link_with_label": (
            "label (https://google.com)",
            "label (https://google.com)",
        ),
        "formula_link_url_only": ("https://google.com", "https://google.com"),
        "formula_multipleselect": ("", "C,D,E"),
        "formula_multiple_collaborators": ("", collaborators),
        "count": ("0", "3"),
        "rollup": ("0.000", "-122.222"),
        "duration_rollup_sum": ("0:00", "0:04"),
        "duration_rollup_avg": ("0:00", "0:02"),
        "lookup": ("", "linked_row_1,linked_row_2,"),
        "multiple_collaborators_lookup": ("", nested_collaborators),
        "uuid": (
            "00000000-0000-4000-8000-000000000001",
            "00000000-0000-4000-8000-000000000002",
        ),
        "autonumber": ("1", "2"),
        "password": ("", "True"),
        "form_view_edit_row": (
            get_form_view_edit_row_url(context, blank_row),
            get_form_view_edit_row_url(context, row),
        ),
        "button": ("", ""),
        "ai": ("", "I'm an AI."),
        "ai_choice": ("", "Object"),
    }
    assert list(header) == list(expected.keys())
    for name, (blank_value, value) in expected.items():
        assert actual_blank[name] == blank_value, name
        assert actual[name] == value, name

    # Every single cell is stored as text, nothing is numeric or boolean.
    assert {
        cell.data_type
        for r in sheet.iter_rows()
        for cell in r
        if cell.value is not None
    } == {"s"}


@pytest.mark.django_db
def test_excel_export_header_option_and_columns(data_fixture, run_export):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    primary = data_fixture.create_text_field(table=table, name="name", primary=True)
    other = data_fixture.create_text_field(table=table, name="name", order=2)
    view = data_fixture.create_grid_view(table=table)
    RowHandler().force_create_rows(
        user, table, [{primary.db_column: "p", other.db_column: "o"}]
    )

    _, content = run_export(table, view, user, {"exporter_type": "excel"})
    # The header holds the display names, also if they are duplicated.
    assert read_sheet(content)[0] == [["id", "name", "name"], ["1", "p", "o"]]

    _, content = run_export(
        table, view, user, {"exporter_type": "excel", "excel_include_header": False}
    )
    assert read_sheet(content)[0] == [["1", "p", "o"]]

    _, content = run_export(
        table, view, user, {"exporter_type": "excel", "include_row_id": False}
    )
    assert read_sheet(content)[0] == [["name", "name"], ["p", "o"]]

    _, content = run_export(
        table,
        view,
        user,
        {"exporter_type": "excel", "include_primary_field": False},
    )
    assert read_sheet(content)[0] == [["id", "name"], ["1", "o"]]

    _, content = run_export(
        table,
        view,
        user,
        {
            "exporter_type": "excel",
            "include_row_id": False,
            "include_primary_field": False,
            "excel_include_header": False,
        },
    )
    assert read_sheet(content)[0] == [["o"]]


@pytest.mark.django_db
def test_excel_export_empty_table_only_has_header(data_fixture, run_export):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    data_fixture.create_text_field(table=table, name="name", primary=True)
    view = data_fixture.create_grid_view(table=table)

    _, content = run_export(table, view, user, {"exporter_type": "excel"})

    assert read_sheet(content)[0] == [["id", "name"]]


@pytest.mark.django_db
def test_excel_export_sanitises_cells(data_fixture, run_export):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    # A header that is a formula and holds a control character.
    primary = data_fixture.create_text_field(
        table=table, name="=HYPERLINK(1)\x01", primary=True
    )
    other = data_fixture.create_text_field(table=table, name="other", order=2)
    view = data_fixture.create_grid_view(table=table)
    RowHandler().force_create_rows(
        user,
        table,
        [
            {
                primary.db_column: "=1+1",
                other.db_column: "a\x01b\x0bc\x1fd\te\nf\rg",
            },
            {primary.db_column: "+1", other.db_column: "@SUM(1)"},
        ],
    )

    _, content = run_export(table, view, user, {"exporter_type": "excel"})

    rows, sheet = read_sheet(content)
    assert rows[0] == ["id", "=HYPERLINK(1)", "other"]
    # Tab, new line and carriage return are legal and kept, the rest is removed.
    assert rows[1] == ["1", "=1+1", "abcd\te\nf\rg"]
    assert rows[2] == ["2", "+1", "@SUM(1)"]
    # Nothing can ever be interpreted as a formula.
    assert {
        cell.data_type
        for r in sheet.iter_rows()
        for cell in r
        if cell.value is not None
    } == {"s"}
    assert sheet["B1"].data_type == "s"
    assert sheet["B2"].data_type == "s"
