import pytest

from baserow.contrib.data_sync_types.models import LocalBaserowTableDataSync
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import data_sync_type_registry
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.models import SingleSelectField
from baserow.contrib.database.rows.handler import RowHandler


def _create_sync(data_fixture, user, table):
    database = data_fixture.create_database_application(
        user=user, workspace=table.database.workspace
    )
    properties = data_sync_type_registry.get("local_baserow_table").get_properties(
        LocalBaserowTableDataSync(source_table_id=table.id, authorized_user=user)
    )
    handler = DataSyncHandler()
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="Synced",
        type_name="local_baserow_table",
        synced_properties=[p.key for p in properties],
        source_table_id=table.id,
    )
    return handler, data_sync, properties


@pytest.mark.django_db
def test_local_baserow_table_ai_fields(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user, name="Source")
    data_fixture.create_text_field(table=table, name="Name", primary=True)
    base = {
        "ai_generative_ai_type": "test_generative_ai",
        "ai_generative_ai_model": "test_1",
        "ai_prompt": "'x'",
    }
    text_ai = FieldHandler().create_field(
        user, table, "ai", name="AI text", ai_output_type="text", **base
    )
    choice_ai = FieldHandler().create_field(
        user,
        table,
        "ai",
        name="AI choice",
        ai_output_type="choice",
        select_options=[{"value": "a", "color": "red"}],
        **base,
    )
    option = choice_ai.select_options.first()
    table.get_model().objects.create(
        **{f"field_{text_ai.id}": "generated", f"field_{choice_ai.id}_id": option.id}
    )

    handler, data_sync, _ = _create_sync(data_fixture, user, table)
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    data_sync.refresh_from_db()
    assert data_sync.last_error is None

    synced = {
        p.key: p.field.specific
        for p in DataSyncSyncedProperty.objects.filter(data_sync=data_sync)
    }
    text_target = synced[f"field_{text_ai.id}"]
    choice_target = synced[f"field_{choice_ai.id}"]
    assert text_target._meta.model_name == "longtextfield"
    assert isinstance(choice_target, SingleSelectField)
    row = data_sync.table.get_model().objects.get()
    assert getattr(row, f"field_{text_target.id}") == "generated"
    assert getattr(row, f"field_{choice_target.id}").value == "a"


@pytest.mark.django_db
def test_local_baserow_table_misc_field_types(data_fixture):
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user, name="Source")
    data_fixture.create_text_field(table=table, name="Name", primary=True)
    created = {}
    for field_type, extra in [
        ("long_text", {}),
        ("url", {}),
        ("email", {}),
        ("rating", {"max_value": 7}),
        ("boolean", {}),
        ("date", {"date_include_time": True}),
        ("duration", {"duration_format": "h:mm"}),
        ("file", {}),
        ("phone_number", {}),
        ("last_modified", {}),
    ]:
        created[field_type] = FieldHandler().create_field(
            user, table, field_type, name=field_type, **extra
        )
    RowHandler().create_row(
        user,
        table,
        {
            f"field_{created['rating'].id}": 3,
            f"field_{created['boolean'].id}": True,
            f"field_{created['url'].id}": "https://baserow.io",
        },
    )

    handler, data_sync, properties = _create_sync(data_fixture, user, table)
    assert len(properties) == 12
    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    data_sync.refresh_from_db()
    assert data_sync.last_error is None

    synced = {
        p.key: p.field.specific
        for p in DataSyncSyncedProperty.objects.filter(data_sync=data_sync)
    }

    def target(field_type):
        return synced[f"field_{created[field_type].id}"]

    assert target("rating").max_value == 7
    assert target("duration").duration_format == "h:mm"
    assert target("last_modified")._meta.model_name == "datefield"
    row = data_sync.table.get_model().objects.get()
    assert getattr(row, f"field_{target('rating').id}") == 3
    assert getattr(row, f"field_{target('boolean').id}") is True
    assert getattr(row, f"field_{target('url').id}") == "https://baserow.io"
