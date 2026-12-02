from types import SimpleNamespace
from unittest.mock import patch

import pytest

from baserow.contrib.ai_field.handler import AIFieldHandler
from baserow.contrib.ai_field.models import AIField
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.rows.handler import RowHandler
from baserow.core.generative_ai.registries import generative_ai_model_type_registry
from baserow.core.registries import ImportExportConfig


def _values(source, **kwargs):
    values = {
        "name": "AI",
        "ai_generative_ai_type": "test_generative_ai",
        "ai_generative_ai_model": "test_1",
        "ai_output_type": "text",
        "ai_prompt": f"get('fields.field_{source.id}')",
    }
    values.update(kwargs)
    return values


@pytest.mark.django_db
def test_generate_formula_with_ai_sends_schema_and_returns_formula(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    data_fixture.create_text_field(table=table, name="Name")
    model_type = generative_ai_model_type_registry.get("test_generative_ai")

    with patch.object(
        type(model_type),
        "prompt",
        return_value=SimpleNamespace(formula="field('Name')"),
    ) as prompt:
        formula = AIFieldHandler.generate_formula_with_ai(
            table, "test_generative_ai", "test_1", "copy the name"
        )

    assert formula == "field('Name')"
    message = prompt.call_args[0][1]
    assert "Name" in message
    assert "copy the name" in message


@pytest.mark.django_db
def test_field_error_property(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    source = data_fixture.create_text_field(table=table, name="Name")
    field = FieldHandler().create_field(user, table, "ai", **_values(source))
    assert field.error is None

    FieldHandler().delete_field(user, source)
    field.refresh_from_db()
    assert field.error is not None


@pytest.mark.django_db
def test_invalid_model_is_rejected(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    source = data_fixture.create_text_field(table=table, name="Name")
    with pytest.raises(Exception):
        FieldHandler().create_field(
            user, table, "ai", **_values(source, ai_generative_ai_model="nope")
        )


@pytest.mark.django_db
def test_primary_compatibility_follows_output_type(data_fixture):
    from baserow.contrib.database.fields.registries import field_type_registry

    ai_type = field_type_registry.get("ai")
    long_text = field_type_registry.get("long_text")
    assert ai_type.can_be_primary_field(None) == long_text.can_be_primary_field(None)


@pytest.mark.django_db
def test_converter_from_text_and_between_outputs(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, name="Name")
    RowHandler().create_row(user, table, {f"field_{text.id}": "v"})

    field = FieldHandler().update_field(
        user,
        text,
        new_type_name="ai",
        **{k: v for k, v in _values(text).items() if k != "name"},
    )
    assert isinstance(field, AIField)
    row = table.get_model().objects.first()
    assert getattr(row, f"field_{field.id}") is None

    field = FieldHandler().update_field(
        user,
        field,
        ai_output_type="choice",
        select_options=[{"value": "a", "color": "red"}],
    )
    assert field.ai_output_type == "choice"
    assert field.select_options.count() == 1


@pytest.mark.django_db
def test_export_import_remaps_ids(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database, user=user)
    source = data_fixture.create_text_field(table=table, name="Name")
    ai_field = FieldHandler().create_field(
        user, table, "ai", **_values(source, ai_auto_update=True)
    )

    from baserow.contrib.database.application_types import DatabaseApplicationType
    from baserow.core.registries import application_type_registry
    from baserow.core.utils import ChildProgressBuilder

    config = ImportExportConfig(include_permission_data=False)
    app_type = application_type_registry.get("database")
    serialized = app_type.export_serialized(database, config)
    id_mapping = {}
    new_workspace = data_fixture.create_workspace(user=user)
    imported = app_type.import_serialized(
        new_workspace,
        serialized,
        config,
        id_mapping,
        None,
        ChildProgressBuilder.build(None, child_total=100),
    )
    new_ai = AIField.objects.get(table__database=imported)
    new_source = new_ai.table.field_set.get(name="Name")
    assert f"field_{new_source.id}" in str(new_ai.ai_prompt)
    assert f"field_{source.id}" not in str(new_ai.ai_prompt)
    assert not new_ai.ai_auto_update
    assert DatabaseApplicationType and ai_field
