import json

import pytest

from baserow.contrib.database.rows.handler import RowHandler
from baserow.test_utils.helpers import (
    get_form_view_edit_row_url,
    setup_interesting_test_table,
)


def build_expected_rows(context, blank_row, row):
    """
    The expected rich export of the two rows of `setup_interesting_test_table`
    (a blank row and a filled row), keyed by the field names.
    """

    common = {
        "decimal_with_default": "1.8",
        "boolean_with_default": True,
        "last_modified_datetime_us": "01/02/2021 12:00",
        "last_modified_date_us": "01/02/2021",
        "last_modified_datetime_eu": "02/01/2021 12:00",
        "last_modified_date_eu": "02/01/2021",
        "last_modified_datetime_eu_tzone": "02/01/2021 13:00",
        "created_on_datetime_us": "01/02/2021 12:00",
        "created_on_date_us": "01/02/2021",
        "created_on_datetime_eu": "02/01/2021 12:00",
        "created_on_date_eu": "02/01/2021",
        "created_on_datetime_eu_tzone": "02/01/2021 13:00",
        "last_modified_by": "user@example.com",
        "created_by": "user@example.com",
        "single_select_with_default": "BB",
        "multiple_select_with_default": ["M-1", "M-2"],
        "formula_text": "test FORMULA",
        "formula_int": 1,
        "formula_bool": True,
        "formula_decimal": "33.3333333333",
        "formula_dateinterval": "1d 0:00",
        "formula_date": "2020-01-01",
        "formula_link_with_label": {"url": "https://google.com", "label": "label"},
        "formula_link_url_only": {"url": "https://google.com"},
        "button": "",
    }
    blank = {
        "id": 1,
        "text": "",
        "long_text": "",
        "url": "",
        "email": "",
        "negative_int": "",
        "positive_int": "",
        "negative_decimal": "",
        "positive_decimal": "",
        "rating": 0,
        "boolean": False,
        "datetime_us": "",
        "date_us": "",
        "datetime_eu": "",
        "date_eu": "",
        "datetime_eu_tzone_visible": "",
        "datetime_eu_tzone_hidden": "",
        "duration_hm": "",
        "duration_hms": "",
        "duration_hms_s": "",
        "duration_hms_ss": "",
        "duration_hms_sss": "",
        "duration_dh": "",
        "duration_dhm": "",
        "duration_dhms": "",
        "link_row": [],
        "self_link_row": [],
        "link_row_without_related": [],
        "decimal_link_row": [],
        "file_link_row": [],
        "multiple_collaborators_link_row": [],
        "file": [],
        "single_select": "",
        "multiple_select": [],
        "multiple_collaborators": [],
        "phone_number": "",
        "formula_singleselect": "",
        "formula_email": "",
        "formula_multipleselect": [],
        "formula_multiple_collaborators": [],
        "count": 0,
        "rollup": "0.000",
        "duration_rollup_sum": "0:00",
        "duration_rollup_avg": "0:00",
        "lookup": [],
        "multiple_collaborators_lookup": [],
        "uuid": "00000000-0000-4000-8000-000000000001",
        "autonumber": 1,
        "password": "",
        "form_view_edit_row": get_form_view_edit_row_url(context, blank_row),
        "ai": "",
        "ai_choice": "",
        **common,
    }
    url = "http://localhost:8000/media/user_files"
    filled = {
        "id": 2,
        "text": "text",
        "long_text": "long_text",
        "url": "https://www.google.com",
        "email": "test@example.com",
        "negative_int": -1,
        "positive_int": 1,
        "negative_decimal": "-1.2",
        "positive_decimal": "1.2",
        "rating": 3,
        "boolean": True,
        "datetime_us": "02/01/2020 01:23",
        "date_us": "02/01/2020",
        "datetime_eu": "01/02/2020 01:23",
        "date_eu": "01/02/2020",
        "datetime_eu_tzone_visible": "01/02/2020 02:23",
        "datetime_eu_tzone_hidden": "01/02/2020 02:23",
        "duration_hm": "1:01",
        "duration_hms": "1:01:06",
        "duration_hms_s": "1:01:06.6",
        "duration_hms_ss": "1:01:06.66",
        "duration_hms_sss": "1:01:06.666",
        "duration_dh": "1d 1h",
        "duration_dhm": "1d 1:01",
        "duration_dhms": "1d 1:01:06",
        "link_row": ["linked_row_1", "linked_row_2", ""],
        "self_link_row": ["unnamed row 1"],
        "link_row_without_related": ["linked_row_1", "linked_row_2"],
        "decimal_link_row": ["1.234", "-123.456", "unnamed row 3"],
        "file_link_row": [
            [{"visible_name": "name.txt", "url": f"{url}/test_hash.txt"}],
            "unnamed row 2",
        ],
        "multiple_collaborators_link_row": [
            ["User2 <user2@example.com>", "User3 <user3@example.com>"],
            ["User2 <user2@example.com>"],
        ],
        "file": [
            {"visible_name": "a.txt", "url": f"{url}/hashed_name.txt"},
            {"visible_name": "b.txt", "url": f"{url}/other_name.txt"},
        ],
        "single_select": "A",
        "multiple_select": ["D", "C", "E"],
        "multiple_collaborators": [
            "User2 <user2@example.com>",
            "User3 <user3@example.com>",
        ],
        "phone_number": "+4412345678",
        "formula_singleselect": "A",
        "formula_email": "test@example.com",
        "formula_multipleselect": ["C", "D", "E"],
        "formula_multiple_collaborators": [
            "User2 <user2@example.com>",
            "User3 <user3@example.com>",
        ],
        "count": 3,
        "rollup": "-122.222",
        "duration_rollup_sum": "0:04",
        "duration_rollup_avg": "0:02",
        "lookup": ["linked_row_1", "linked_row_2", ""],
        "multiple_collaborators_lookup": [
            ["User2 <user2@example.com>", "User3 <user3@example.com>"],
            ["User2 <user2@example.com>"],
        ],
        "uuid": "00000000-0000-4000-8000-000000000002",
        "autonumber": 2,
        "password": True,
        "form_view_edit_row": get_form_view_edit_row_url(context, row),
        "ai": "I'm an AI.",
        "ai_choice": "Object",
        **common,
    }
    return blank, filled


@pytest.mark.django_db
def test_json_export_of_every_field_type(data_fixture, run_export):
    table, user, row, blank_row, context = setup_interesting_test_table(
        data_fixture, user_kwargs={"email": "user@example.com"}
    )
    view = data_fixture.create_grid_view(table=table)

    job, content = run_export(table, view, user, {"exporter_type": "json"})

    assert job.state == "finished"
    assert job.exported_file_name.endswith(".json")
    text = content.decode()
    assert text.startswith("[\n{\n    ")
    assert text.endswith("}\n]\n")
    rows = json.loads(text)
    blank_expected, filled_expected = build_expected_rows(context, blank_row, row)
    assert len(rows) == 2
    for actual, expected in zip(rows, (blank_expected, filled_expected)):
        # Compare field by field to get a readable failure.
        assert set(actual) == set(expected), set(actual) ^ set(expected)
        for key, value in expected.items():
            assert actual[key] == value, key
    # Column order is the field order, starting with the row id.
    assert list(rows[0].keys())[:3] == ["id", "text", "long_text"]


@pytest.mark.django_db
def test_json_export_exact_format_and_empty_table(data_fixture, run_export):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    data_fixture.create_text_field(table=table, name="Name", primary=True)
    view = data_fixture.create_grid_view(table=table)

    _, content = run_export(table, view, user, {"exporter_type": "json"})
    assert content.decode() == "[\n\n]\n"

    model = table.get_model()
    RowHandler().force_create_rows(user, table, [{}, {}], model=model)
    _, content = run_export(table, view, user, {"exporter_type": "json"})
    assert content.decode() == (
        '[\n{\n    "id": 1,\n    "Name": ""\n},\n{\n    "id": 2,\n    "Name": ""\n}\n]\n'
    )


@pytest.mark.django_db
def test_json_export_makes_duplicate_field_names_unique(data_fixture, run_export):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    first = data_fixture.create_text_field(table=table, name="name", primary=True)
    second = data_fixture.create_text_field(table=table, name="name", order=2)
    third = data_fixture.create_text_field(table=table, name="name", order=3)
    id_named = data_fixture.create_text_field(table=table, name="id", order=4)
    view = data_fixture.create_grid_view(table=table)
    RowHandler().force_create_rows(
        user,
        table,
        [
            {
                first.db_column: "a",
                second.db_column: "b",
                third.db_column: "c",
                id_named.db_column: "d",
            }
        ],
    )

    _, content = run_export(table, view, user, {"exporter_type": "json"})

    assert json.loads(content) == [
        {"id": 1, "name": "a", "name 2": "b", "name 3": "c", "id 2": "d"}
    ]


@pytest.mark.django_db
def test_json_export_without_row_id_and_primary_field(data_fixture, run_export):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    primary = data_fixture.create_text_field(table=table, name="primary", primary=True)
    other = data_fixture.create_text_field(table=table, name="other", order=2)
    view = data_fixture.create_grid_view(table=table)
    RowHandler().force_create_rows(
        user, table, [{primary.db_column: "p", other.db_column: "o"}]
    )

    _, content = run_export(
        table,
        view,
        user,
        {"exporter_type": "json", "include_row_id": False},
    )
    assert json.loads(content) == [{"primary": "p", "other": "o"}]

    _, content = run_export(
        table,
        view,
        user,
        {"exporter_type": "json", "include_primary_field": False},
    )
    assert json.loads(content) == [{"id": 1, "other": "o"}]

    _, content = run_export(
        table,
        view,
        user,
        {
            "exporter_type": "json",
            "include_row_id": False,
            "include_primary_field": False,
        },
    )
    assert json.loads(content) == [{"other": "o"}]


@pytest.mark.django_db
def test_json_export_respects_charset_and_escapes_non_ascii(data_fixture, run_export):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_text_field(table=table, name="Ünï", primary=True)
    view = data_fixture.create_grid_view(table=table)
    RowHandler().force_create_rows(user, table, [{field.db_column: "ê€"}])

    _, content = run_export(
        table,
        view,
        user,
        {"exporter_type": "json", "export_charset": "iso-8859-1"},
    )
    # json.dumps escapes non ascii, so every charset can hold the result.
    assert b"\\u00ea\\u20ac" in content
    assert json.loads(content.decode("iso-8859-1")) == [{"id": 1, "Ünï": "ê€"}]


@pytest.mark.django_db
def test_json_export_respects_view_filters_sorts_and_hidden_fields(
    data_fixture, run_export
):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, name="text", primary=True)
    hidden = data_fixture.create_text_field(table=table, name="hidden", order=2)
    view = data_fixture.create_grid_view(table=table)
    data_fixture.create_grid_view_field_option(view, hidden, hidden=True)
    data_fixture.create_view_sort(view=view, field=text, order="DESC")
    RowHandler().force_create_rows(
        user, table, [{text.db_column: "A"}, {text.db_column: "Z"}]
    )

    _, content = run_export(table, view, user, {"exporter_type": "json"})

    assert json.loads(content) == [{"id": 2, "text": "Z"}, {"id": 1, "text": "A"}]
