from decimal import Decimal

import pytest

from baserow.contrib.data_sync_types.models import LocalBaserowTableDataSync
from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import DataSync, DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import data_sync_type_registry
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.models import (
    DateField,
    NumberField,
    SingleSelectField,
    TextField,
)
from baserow.contrib.database.rows.handler import RowHandler
from baserow.core.exceptions import PermissionException
from baserow.core.models import Template
from baserow.core.registries import ImportExportConfig


def _create_source(data_fixture, user):
    source_table = data_fixture.create_database_table(user=user, name="Source")
    text = data_fixture.create_text_field(
        table=source_table, name="Name", primary=True, text_default="x"
    )
    number = data_fixture.create_number_field(
        table=source_table, name="Amount", number_decimal_places=2
    )
    select = data_fixture.create_single_select_field(table=source_table, name="Kind")
    option_a = data_fixture.create_select_option(field=select, value="A", color="red")
    option_b = data_fixture.create_select_option(field=select, value="B", color="blue")
    uuid = FieldHandler().create_field(user, source_table, "uuid", name="Identifier")
    autonumber = FieldHandler().create_field(
        user, source_table, "autonumber", name="Counter"
    )
    created_on = FieldHandler().create_field(
        user, source_table, "created_on", name="Created", date_include_time=True
    )
    # Not supported
    FieldHandler().create_field(user, source_table, "multiple_select", name="Tags")
    model = source_table.get_model()
    row_1 = model.objects.create(
        **{
            f"field_{text.id}": "one",
            f"field_{number.id}": Decimal("1.50"),
            f"field_{select.id}_id": option_a.id,
        }
    )
    row_2 = model.objects.create(
        **{
            f"field_{text.id}": "two",
            f"field_{number.id}": Decimal("2.00"),
            f"field_{select.id}_id": option_b.id,
        }
    )
    return {
        "table": source_table,
        "text": text,
        "number": number,
        "select": select,
        "options": [option_a, option_b],
        "uuid": uuid,
        "autonumber": autonumber,
        "created_on": created_on,
        "rows": [row_1, row_2],
    }


def _create_sync(data_fixture, user, source, **values):
    database = data_fixture.create_database_application(
        user=user, workspace=source["table"].database.workspace
    )
    handler = DataSyncHandler()
    properties = data_sync_type_registry.get("local_baserow_table").get_properties(
        LocalBaserowTableDataSync(
            source_table_id=source["table"].id,
            authorized_user=user,
            source_table_view_id=values.get("source_table_view_id"),
        )
    )
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="Synced",
        type_name="local_baserow_table",
        synced_properties=[p.key for p in properties],
        source_table_id=source["table"].id,
        **values,
    )
    return handler, data_sync, properties


@pytest.mark.django_db
def test_local_baserow_table_sync(data_fixture):
    user = data_fixture.create_user()
    source = _create_source(data_fixture, user)
    handler, data_sync, properties = _create_sync(data_fixture, user, source)

    keys = [p.key for p in properties]
    # The primary field comes first, the multiple select field is not supported.
    assert keys[:2] == ["id", f"field_{source['text'].id}"]
    assert set(keys) == {
        "id",
        f"field_{source['text'].id}",
        f"field_{source['number'].id}",
        f"field_{source['select'].id}",
        f"field_{source['uuid'].id}",
        f"field_{source['autonumber'].id}",
        f"field_{source['created_on'].id}",
    }
    assert properties[0].unique_primary
    assert data_sync.specific.authorized_user_id == user.id

    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    data_sync.refresh_from_db()
    assert data_sync.last_error is None

    synced = {
        p.key: p.field.specific
        for p in DataSyncSyncedProperty.objects.filter(data_sync=data_sync)
    }
    assert isinstance(synced[f"field_{source['text'].id}"], TextField)
    assert synced[f"field_{source['text'].id}"].text_default == "x"
    number_field = synced[f"field_{source['number'].id}"]
    assert isinstance(number_field, NumberField)
    assert number_field.number_decimal_places == 2
    # uuid -> text, autonumber -> number, created_on -> date
    assert isinstance(synced[f"field_{source['uuid'].id}"], TextField)
    autonumber_field = synced[f"field_{source['autonumber'].id}"]
    assert isinstance(autonumber_field, NumberField)
    assert autonumber_field.number_decimal_places == 0
    created_field = synced[f"field_{source['created_on'].id}"]
    assert isinstance(created_field, DateField)
    assert created_field.date_include_time is True
    select_field = synced[f"field_{source['select'].id}"]
    assert isinstance(select_field, SingleSelectField)
    assert all(f.immutable_properties and f.immutable_type for f in synced.values())

    option_values = {o.value for o in select_field.select_options.all()}
    assert option_values == {"A", "B"}

    model = data_sync.table.get_model()
    rows = list(model.objects.all().order_by("id"))
    assert len(rows) == 2

    def value(row, key):
        return getattr(row, f"field_{synced[key].id}")

    source_row = source["rows"][0]
    assert value(rows[0], "id") == Decimal(source_row.id)
    assert value(rows[0], f"field_{source['text'].id}") == "one"
    assert value(rows[0], f"field_{source['number'].id}") == Decimal("1.50")
    assert value(rows[0], f"field_{source['select'].id}").value == "A"
    assert value(rows[1], f"field_{source['select'].id}").value == "B"
    assert value(rows[0], f"field_{source['uuid'].id}") == str(
        getattr(source_row, f"field_{source['uuid'].id}")
    )

    # A second sync is idempotent and picks up changes.
    source["table"].get_model().objects.filter(id=source_row.id).update(
        **{f"field_{source['text'].id}": "changed"}
    )
    source["table"].get_model().objects.filter(id=source["rows"][1].id).delete()
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    rows = list(model.objects.all())
    assert len(rows) == 1
    assert value(rows[0], f"field_{source['text'].id}") == "changed"


@pytest.mark.django_db
def test_local_baserow_table_view_filters_and_hidden_fields(data_fixture):
    user = data_fixture.create_user()
    source = _create_source(data_fixture, user)
    view = data_fixture.create_grid_view(user=user, table=source["table"])
    data_fixture.create_grid_view_field_option(
        view, source["number"], hidden=True, order=1
    )
    data_fixture.create_view_filter(
        view=view, field=source["text"], type="equal", value="two"
    )

    handler, data_sync, properties = _create_sync(
        data_fixture, user, source, source_table_view_id=view.id
    )
    keys = [p.key for p in properties]
    assert f"field_{source['number'].id}" not in keys
    assert f"field_{source['text'].id}" in keys

    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    rows = list(data_sync.table.get_model().objects.all())
    assert len(rows) == 1


@pytest.mark.django_db
def test_local_baserow_table_errors(data_fixture):
    user = data_fixture.create_user()
    other_user = data_fixture.create_user()
    source = _create_source(data_fixture, user)
    data_sync_type = data_sync_type_registry.get("local_baserow_table")

    # No permissions
    instance = LocalBaserowTableDataSync(
        source_table_id=source["table"].id, authorized_user=other_user
    )
    with pytest.raises(SyncError, match="The authorized user doesn't have access"):
        data_sync_type.get_properties(instance)

    # Missing table
    instance = LocalBaserowTableDataSync(source_table_id=999999, authorized_user=user)
    with pytest.raises(SyncError, match="The source table doesn't exist."):
        data_sync_type.get_properties(instance)
    instance = LocalBaserowTableDataSync(source_table_id=None, authorized_user=user)
    with pytest.raises(SyncError, match="The source table doesn't exist."):
        data_sync_type.get_properties(instance)

    # Missing view
    instance = LocalBaserowTableDataSync(
        source_table_id=source["table"].id,
        source_table_view_id=9999,
        authorized_user=user,
    )
    with pytest.raises(SyncError, match="The view with id 9999 does not exist."):
        data_sync_type.get_properties(instance)

    # User template
    Template.objects.create(
        type=Template.Type.USER,
        name="t",
        slug="t",
        icon="x",
        workspace=source["table"].database.workspace,
        owner=user,
    )
    source["table"].database.workspace.save()
    with pytest.raises(SyncError, match="A table of a user template can't be synced."):
        data_sync_type.get_properties(
            LocalBaserowTableDataSync(
                source_table_id=source["table"].id, authorized_user=user
            )
        )


@pytest.mark.django_db
def test_local_baserow_table_deleted_source_fails_sync(data_fixture):
    user = data_fixture.create_user()
    source = _create_source(data_fixture, user)
    handler, data_sync, _ = _create_sync(data_fixture, user, source)
    LocalBaserowTableDataSync.objects.filter(id=data_sync.id).update(source_table=None)
    data_sync = DataSync.objects.get(id=data_sync.id).specific
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    data_sync.refresh_from_db()
    assert data_sync.last_error == "The source table doesn't exist."


@pytest.mark.django_db
def test_local_baserow_table_authorized_user_set_by_server(data_fixture):
    user = data_fixture.create_user()
    other_user = data_fixture.create_user()
    source = _create_source(data_fixture, user)
    data_sync_type = data_sync_type_registry.get("local_baserow_table")
    values = data_sync_type.prepare_values(
        user,
        {
            "source_table_id": source["table"].id,
            "authorized_user_id": other_user.id,
        },
    )
    assert values["authorized_user_id"] == user.id
    # Not touched when the source isn't changed.
    values = data_sync_type.prepare_values(user, {"delete_unmatched_rows": False})
    assert "authorized_user_id" not in values

    handler, data_sync, _ = _create_sync(data_fixture, user, source)
    LocalBaserowTableDataSync.objects.filter(id=data_sync.id).update(
        authorized_user=None
    )
    data_sync = DataSync.objects.get(id=data_sync.id).specific
    data_sync_type.before_sync_table(user, data_sync)
    data_sync.refresh_from_db()
    assert data_sync.authorized_user_id == user.id
    assert data_sync_type.get_connection_fields() == []


@pytest.mark.django_db
def test_local_baserow_table_changing_source_needs_access(data_fixture):
    owner = data_fixture.create_user()
    editor = data_fixture.create_user()
    source = _create_source(data_fixture, owner)
    other_source = _create_source(data_fixture, owner)

    shared_workspace = data_fixture.create_workspace(
        custom_permissions=[(owner, "ADMIN"), (editor, "EDITOR")]
    )
    database = data_fixture.create_database_application(
        user=owner, workspace=shared_workspace
    )
    handler = DataSyncHandler()
    existing_properties = [
        "id",
        f"field_{source['text'].id}",
        f"field_{source['number'].id}",
    ]
    data_sync = handler.create_data_sync_table(
        user=owner,
        database=database,
        table_name="Synced",
        type_name="local_baserow_table",
        synced_properties=existing_properties,
        source_table_id=source["table"].id,
    )

    # Changing the source needs access to the new source table.
    with pytest.raises(PermissionException):
        handler.update_data_sync_table(
            user=editor,
            data_sync=data_sync,
            synced_properties=["id"],
            source_table_id=other_source["table"].id,
        )

    # Extending what is synced also exposes more of the source, so it needs access.
    with pytest.raises(PermissionException):
        handler.update_data_sync_table(
            user=editor,
            data_sync=data_sync,
            synced_properties=existing_properties
            + [f"field_{source['select'].id}"],
        )

    # The owner can read the source and change it.
    updated = handler.update_data_sync_table(
        user=owner,
        data_sync=data_sync,
        synced_properties=["id"],
        source_table_id=other_source["table"].id,
    )
    assert updated.source_table_id == other_source["table"].id


@pytest.mark.django_db
def test_local_baserow_table_update_changes_authorized_user(data_fixture):
    user = data_fixture.create_user()
    source = _create_source(data_fixture, user)
    handler, data_sync, properties = _create_sync(data_fixture, user, source)
    other_source = _create_source(data_fixture, user)
    updated = handler.update_data_sync_table(
        user=user,
        data_sync=data_sync,
        synced_properties=[],
        source_table_id=other_source["table"].id,
        authorized_user_id=99999,
    )
    assert updated.authorized_user_id == user.id
    assert updated.source_table_id == other_source["table"].id


@pytest.mark.django_db
def test_local_baserow_table_export_import_in_same_application(data_fixture):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    database = data_fixture.create_database_application(user=user, workspace=workspace)
    source_table = data_fixture.create_database_table(
        user=user, database=database, name="Source"
    )
    text = data_fixture.create_text_field(table=source_table, name="Name", primary=True)
    select = data_fixture.create_single_select_field(table=source_table, name="Kind")
    data_fixture.create_select_option(field=select, value="A")
    source_table.get_model().objects.create(**{f"field_{text.id}": "hi"})

    properties = [
        "id",
        f"field_{text.id}",
        f"field_{select.id}",
    ]
    handler = DataSyncHandler()
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="Synced",
        type_name="local_baserow_table",
        synced_properties=properties,
        source_table_id=source_table.id,
    )
    handler.sync_data_sync_table(user=user, data_sync=data_sync)

    from baserow.core.registries import application_type_registry

    application_type = application_type_registry.get("database")
    config = ImportExportConfig(include_permission_data=False, is_duplicate=True)
    exported = application_type.export_serialized(database, config)

    new_workspace = data_fixture.create_workspace(user=user)
    id_mapping = {}
    imported = application_type.import_serialized(
        new_workspace, exported, config, id_mapping
    )
    assert imported is not None

    new_tables = {t.name: t for t in imported.table_set.all()}
    new_synced = new_tables["Synced"]
    new_sync = new_synced.data_sync.specific
    assert new_sync.source_table_id == new_tables["Source"].id
    assert new_sync.authorized_user_id is None

    new_text = new_tables["Source"].field_set.get(name="Name")
    new_select = new_tables["Source"].field_set.get(name="Kind")
    keys = set(new_sync.synced_properties.values_list("key", flat=True))
    assert keys == {"id", f"field_{new_text.id}", f"field_{new_select.id}"}

    select_property = new_sync.synced_properties.get(key=f"field_{new_select.id}")
    mapping = select_property.metadata["select_options_mapping"]
    target_option_ids = {
        o.id for o in select_property.field.specific.select_options.all()
    }
    source_option_ids = {str(o.id) for o in new_select.specific.select_options.all()}
    assert set(mapping.keys()) == source_option_ids
    assert set(mapping.values()) == target_option_ids

    # The first sync of the imported table sets the authorized user.
    new_handler = DataSyncHandler()
    new_handler.sync_data_sync_table(user=user, data_sync=new_sync)
    new_sync.refresh_from_db()
    assert new_sync.authorized_user_id == user.id
    assert new_sync.last_error is None
    assert new_synced.get_model().objects.count() == 1


@pytest.mark.django_db
def test_local_baserow_table_import_without_source_unlocks_table(data_fixture):
    user = data_fixture.create_user()
    source = _create_source(data_fixture, user)
    handler, data_sync, _ = _create_sync(data_fixture, user, source)
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    synced_table = data_sync.table
    database = synced_table.database

    from baserow.core.registries import application_type_registry

    application_type = application_type_registry.get("database")
    config = ImportExportConfig(include_permission_data=False)
    exported = application_type.export_serialized(database, config)

    new_workspace = data_fixture.create_workspace(user=user)
    imported = application_type.import_serialized(new_workspace, exported, config, {})
    new_table = imported.table_set.get(name="Synced")
    assert not hasattr(new_table, "data_sync")
    fields = list(new_table.field_set.all())
    assert fields
    assert not any(
        f.read_only or f.immutable_type or f.immutable_properties for f in fields
    )
    # And rows can be created in the regular table.
    RowHandler().create_row(user, new_table, {})
