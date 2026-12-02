from xml.etree import ElementTree

import pytest

from baserow.contrib.database.rows.handler import RowHandler
from baserow.test_utils.helpers import setup_interesting_test_table

from .test_json_exporter import build_expected_rows


def stringify(value):
    """What an expected JSON value looks like once parsed back from the XML."""

    if isinstance(value, bool):
        return "true" if value else "false"
    if value in ([], {}):
        # Empty lists and objects are written as self-closing elements.
        return ""
    if isinstance(value, dict):
        return {k: stringify(v) for k, v in value.items()}
    if isinstance(value, list):
        return [stringify(v) for v in value]
    return str(value)


def parse_element(element):
    children = list(element)
    if not children:
        return element.text or ""
    if all(child.tag == "item" for child in children):
        return [parse_element(child) for child in children]
    return {child.tag: parse_element(child) for child in children}


def parse_rows(content: bytes):
    root = ElementTree.fromstring(content)  # noqa: S314
    assert root.tag == "rows"
    return [{c.tag: parse_element(c) for c in row} for row in root]


@pytest.mark.django_db
def test_xml_export_of_every_field_type(data_fixture, run_export):
    table, user, row, blank_row, context = setup_interesting_test_table(
        data_fixture, user_kwargs={"email": "user@example.com"}
    )
    view = data_fixture.create_grid_view(table=table)

    job, content = run_export(table, view, user, {"exporter_type": "xml"})

    assert job.state == "finished"
    assert job.exported_file_name.endswith(".xml")
    assert content.startswith(b'<?xml version="1.0" encoding="utf-8" ?>\n<rows>\n')
    assert content.endswith(b"</rows>\n")
    # One row per line.
    assert content.decode().count("\n<row>") == 2

    rows = parse_rows(content)
    blank_expected, filled_expected = build_expected_rows(context, blank_row, row)
    assert len(rows) == 2
    for actual, expected in zip(rows, (blank_expected, filled_expected)):
        expected = {k.replace("_", "-"): stringify(v) for k, v in expected.items()}
        assert set(actual) == set(expected), set(actual) ^ set(expected)
        for key, value in expected.items():
            assert actual[key] == value, key

    text = content.decode()
    # Spot check the raw format: nested items, dicts, empties and booleans.
    assert (
        "<file><item><visible_name>a.txt</visible_name>"
        "<url>http://localhost:8000/media/user_files/hashed_name.txt</url></item>"
    ) in text
    assert "<multiple-select><item>D</item><item>C</item><item>E</item>" in text
    assert "<password>true</password>" in text
    assert "<button/>" in text
    assert "<text/>" in text
    assert "<link-row><item>linked_row_1</item><item>linked_row_2</item><item/>" in text
    assert "<item><item>User2 &lt;user2@example.com&gt;</item>" in text


@pytest.mark.django_db
def test_xml_export_empty_table(data_fixture, run_export):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    data_fixture.create_text_field(table=table, name="Name", primary=True)
    view = data_fixture.create_grid_view(table=table)

    _, content = run_export(table, view, user, {"exporter_type": "xml"})

    assert content.decode() == (
        '<?xml version="1.0" encoding="utf-8" ?>\n<rows>\n</rows>\n'
    )


@pytest.mark.django_db
def test_xml_export_sanitises_and_deduplicates_names_and_escapes_values(
    data_fixture, run_export
):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    first = data_fixture.create_text_field(table=table, name="Long Text", primary=True)
    second = data_fixture.create_text_field(table=table, name="Long Text", order=2)
    third = data_fixture.create_text_field(table=table, name="long-text", order=3)
    digits = data_fixture.create_text_field(table=table, name="1 st", order=4)
    symbols = data_fixture.create_text_field(table=table, name="?!?", order=5)
    id_named = data_fixture.create_text_field(table=table, name="id", order=6)
    view = data_fixture.create_grid_view(table=table)
    RowHandler().force_create_rows(
        user,
        table,
        [
            {
                first.db_column: "a & b < c > d",
                second.db_column: "<tag>",
                third.db_column: "plain",
                digits.db_column: "1",
                symbols.db_column: "2",
                id_named.db_column: "3",
            }
        ],
    )

    _, content = run_export(table, view, user, {"exporter_type": "xml"})

    row = parse_rows(content)
    assert row == [
        {
            "id": "1",
            "long-text": "a & b < c > d",
            "long-text-2": "<tag>",
            "long-text-3": "plain",
            "field-1-st": "1",
            f"field-{symbols.id}": "2",
            "id-2": "3",
        }
    ]
    assert b"a &amp; b &lt; c &gt; d" in content


@pytest.mark.django_db
def test_xml_export_without_row_id_and_primary_field(data_fixture, run_export):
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
        {
            "exporter_type": "xml",
            "include_row_id": False,
            "include_primary_field": False,
        },
    )

    assert parse_rows(content) == [{"other": "o"}]


@pytest.mark.django_db
def test_xml_export_charset(data_fixture, run_export):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field = data_fixture.create_text_field(table=table, name="text", primary=True)
    view = data_fixture.create_grid_view(table=table)
    RowHandler().force_create_rows(user, table, [{field.db_column: "ê€"}])

    _, content = run_export(
        table,
        view,
        user,
        {"exporter_type": "xml", "export_charset": "iso-8859-1"},
    )

    assert content.startswith(b'<?xml version="1.0" encoding="iso-8859-1" ?>')
    # The euro sign doesn't exist in this charset, so it becomes a character
    # reference instead of making the document invalid or the export fail.
    assert b"&#8364;" in content
    assert b"<text>\xea&#8364;</text>" in content
    assert parse_rows(content)[0]["text"] == "ê€"
