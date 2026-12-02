import pytest

from baserow.contrib.ai_field.models import AIField
from baserow.contrib.database.fields.handler import FieldHandler


@pytest.mark.django_db
def test_create_text_ai_field_and_serialize(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    text = data_fixture.create_text_field(table=table, name="Name")

    field = FieldHandler().create_field(
        user,
        table,
        "ai",
        name="AI",
        ai_generative_ai_type="test_generative_ai",
        ai_generative_ai_model="test_1",
        ai_output_type="text",
        ai_prompt=f"get('fields.field_{text.id}')",
    )
    assert isinstance(field, AIField)
    assert field.error is None
    model = table.get_model()
    row = model.objects.create(**{f"field_{text.id}": "x"})
    assert getattr(row, f"field_{field.id}") is None


@pytest.mark.django_db
def test_create_choice_ai_field(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    field = FieldHandler().create_field(
        user,
        table,
        "ai",
        name="AI",
        ai_generative_ai_type="test_generative_ai",
        ai_generative_ai_model="test_1",
        ai_output_type="choice",
        ai_prompt="'pick'",
        select_options=[{"value": "a", "color": "red"}],
    )
    assert field.select_options.count() == 1
