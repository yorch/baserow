from baserow.contrib.database.rows.handler import RowHandler


def doc(text="Hello", mention_ids=()):
    content = [{"type": "text", "text": text}]
    for user_id in mention_ids:
        content.append({"type": "mention", "attrs": {"id": user_id, "label": "x"}})
    return {"type": "doc", "content": [{"type": "paragraph", "content": content}]}


def setup(data_fixture, **kwargs):
    """An author and two more members of a workspace with a table and a row."""

    author = data_fixture.create_user(first_name="Author")
    member = data_fixture.create_user(first_name="Member")
    other = data_fixture.create_user(first_name="Other")
    workspace = data_fixture.create_workspace(users=[author, member, other])
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database, name="Tasks")
    field = data_fixture.create_text_field(table=table, primary=True, name="Name")
    row = RowHandler().create_row(
        author, table, values={f"field_{field.id}": "First row"}
    )
    return author, member, other, workspace, table, row
