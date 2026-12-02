from contextlib import ExitStack
from unittest.mock import patch

from django.db import transaction
from django.urls import reverse

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_202_ACCEPTED,
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.ai_field.handler import AIFieldHandler
from baserow.contrib.ai_field.models import AIFieldScheduledUpdate, GenerateAIValuesJob
from baserow.contrib.ai_field.tasks import (
    requeue_stale_ai_field_generations,
    run_queued_ai_field_generation,
    schedule_ai_field_generation,
)
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.rows.operations import UpdateDatabaseRowOperationType
from baserow.contrib.database.views.operations import UpdateViewRowOperationType
from baserow.core.exceptions import PermissionDenied
from baserow.core.handler import CoreHandler
from baserow.core.jobs.handler import JobHandler
from baserow.core.jobs.registries import job_type_registry
from baserow.core.utils import Progress


def _create_ai_field(data_fixture, user, table, source, **kwargs):
    values = {
        "name": "AI",
        "ai_generative_ai_type": "test_generative_ai",
        "ai_generative_ai_model": "test_1",
        "ai_output_type": "text",
        "ai_prompt": f"concat('Hello ', get('fields.field_{source.id}'))",
    }
    values.update(kwargs)
    return FieldHandler().create_field(user, table, "ai", **values)


@pytest.fixture
def ai_setup(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    user = data_fixture.create_user()
    table = data_fixture.create_database_table(user=user)
    source = data_fixture.create_text_field(table=table, name="Name")
    field = _create_ai_field(data_fixture, user, table, source)
    model = table.get_model()
    rows = [
        model.objects.create(**{f"field_{source.id}": value})
        for value in ("a", "b", "c")
    ]
    return user, table, source, field, rows


@pytest.mark.django_db(transaction=True)
def test_generate_rows_job(data_fixture, ai_setup):
    user, table, source, field, rows = ai_setup

    job = JobHandler().create_and_start_job(
        user,
        "generate_ai_values",
        sync=True,
        field_id=field.id,
        row_ids=[rows[0].id, rows[1].id],
    )
    assert job.state == "finished"
    model = table.get_model()
    values = {row.id: getattr(row, f"field_{field.id}") for row in model.objects.all()}
    assert "Hello a" in values[rows[0].id]
    assert "Hello b" in values[rows[1].id]
    assert values[rows[2].id] is None


@pytest.mark.django_db(transaction=True)
def test_generate_table_job_only_empty(data_fixture, ai_setup):
    user, table, source, field, rows = ai_setup
    model = table.get_model()
    model.objects.filter(id=rows[0].id).update(**{f"field_{field.id}": "keep"})

    job = JobHandler().create_and_start_job(
        user,
        "generate_ai_values",
        sync=True,
        field_id=field.id,
        only_empty=True,
    )
    assert job.state == "finished"
    values = {row.id: getattr(row, f"field_{field.id}") for row in model.objects.all()}
    assert values[rows[0].id] == "keep"
    assert "Hello b" in values[rows[1].id]


@pytest.mark.django_db(transaction=True)
def test_generate_choice_job(data_fixture):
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
        select_options=[{"value": "first", "color": "red"}],
    )
    row = table.get_model().objects.create()
    job = JobHandler().create_and_start_job(
        user, "generate_ai_values", sync=True, field_id=field.id, row_ids=[row.id]
    )
    assert job.state == "finished"
    row = table.get_model().objects.get(id=row.id)
    assert getattr(row, f"field_{field.id}").value == "first"


@pytest.mark.django_db(transaction=True)
def test_generate_job_prompt_error_and_missing_rows(data_fixture, ai_setup):
    user, table, source, field, rows = ai_setup
    from baserow.contrib.database.rows.exceptions import RowDoesNotExist

    with pytest.raises(RowDoesNotExist):
        JobHandler().create_and_start_job(
            user, "generate_ai_values", sync=True, field_id=field.id, row_ids=[9999]
        )


@pytest.mark.django_db(transaction=True)
def test_generate_values_api(data_fixture, api_client, ai_setup):
    user, table, source, field, rows = ai_setup
    token = data_fixture.generate_token(user)
    url = reverse(
        "api:ai_field:async_generate_ai_field_values",
        kwargs={"field_id": field.id},
    )
    response = api_client.post(
        url,
        {"row_ids": [rows[0].id]},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_202_ACCEPTED, response.json()
    assert response.json()["type"] == "generate_ai_values"

    response = api_client.post(
        reverse(
            "api:ai_field:async_generate_ai_field_values",
            kwargs={"field_id": 99999},
        ),
        {"row_ids": [1]},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_FIELD_DOES_NOT_EXIST"


@pytest.mark.django_db(transaction=True)
def test_generate_values_api_other_user(data_fixture, api_client, ai_setup):
    user, table, source, field, rows = ai_setup
    _, token = data_fixture.create_user_and_token()
    response = api_client.post(
        reverse(
            "api:ai_field:async_generate_ai_field_values",
            kwargs={"field_id": field.id},
        ),
        {"row_ids": [rows[0].id]},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"


@pytest.mark.django_db
def test_generate_formula_with_ai(data_fixture, api_client, ai_setup):
    user, table, source, field, rows = ai_setup
    token = data_fixture.generate_token(user)
    url = reverse("api:ai_field:generate_ai_formula", kwargs={"table_id": table.id})

    class Result:
        formula = "field('Name')"

    with patch.object(
        AIFieldHandler, "generate_formula_with_ai", return_value="field('Name')"
    ) as mocked:
        response = api_client.post(
            url,
            {
                "ai_type": "test_generative_ai",
                "ai_model": "test_1",
                "ai_prompt": "copy the name",
            },
            format="json",
            HTTP_AUTHORIZATION=f"JWT {token}",
        )
    assert response.status_code == HTTP_200_OK, response.json()
    assert response.json() == {"formula": "field('Name')"}
    assert mocked.called

    response = api_client.post(
        url,
        {
            "ai_type": "test_generative_ai",
            "ai_model": "test_1",
            "ai_prompt": "x" * 1001,
        },
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.django_db(transaction=True)
def test_auto_update_schedule_and_task(data_fixture, ai_setup):
    user, table, source, field, rows = ai_setup
    FieldHandler().update_field(user, field, ai_auto_update=True)

    with patch("baserow.contrib.ai_field.tasks._enqueue_ai_generation"):
        schedule_ai_field_generation(field.id, [rows[0].id, rows[0].id, rows[1].id])
    assert AIFieldScheduledUpdate.objects.filter(field_id=field.id).count() == 2

    run_queued_ai_field_generation(field.id)
    assert AIFieldScheduledUpdate.objects.filter(field_id=field.id).count() == 0
    row = table.get_model().objects.get(id=rows[0].id)
    assert "Hello a" in getattr(row, f"field_{field.id}")


@pytest.mark.django_db(transaction=True)
def test_periodic_task_purges_stale(data_fixture, ai_setup):
    user, table, source, field, rows = ai_setup
    # auto update off: the scheduled rows are purged.
    schedule_ai_field_generation(field.id, [rows[0].id])
    with patch("baserow.contrib.ai_field.tasks._enqueue_ai_generation"):
        requeue_stale_ai_field_generations()
    assert not AIFieldScheduledUpdate.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_dependency_change_schedules_rows(data_fixture, ai_setup):
    user, table, source, field, rows = ai_setup
    FieldHandler().update_field(user, field, ai_auto_update=True)
    with patch("baserow.contrib.ai_field.tasks._enqueue_ai_generation"):
        from baserow.contrib.database.rows.handler import RowHandler

        with transaction.atomic():
            RowHandler().update_rows(
                user, table, [{"id": rows[0].id, f"field_{source.id}": "zzz"}]
            )
    assert AIFieldScheduledUpdate.objects.filter(
        field_id=field.id, row_id=rows[0].id
    ).exists()


def _deny_row_updates():
    """Denies only the update of rows, the user can still see the fields."""

    denied = (UpdateDatabaseRowOperationType.type, UpdateViewRowOperationType.type)
    original_single = CoreHandler.check_permissions
    original_multiple = CoreHandler.check_multiple_permissions

    def check_permissions(self, actor, operation_name, *args, **kwargs):
        if operation_name in denied:
            raise PermissionDenied()
        return original_single(self, actor, operation_name, *args, **kwargs)

    def check_multiple_permissions(self, checks, *args, **kwargs):
        results = original_multiple(self, checks, *args, **kwargs)
        return {
            check: PermissionDenied() if check.operation_name in denied else result
            for check, result in results.items()
        }

    stack = ExitStack()
    stack.enter_context(
        patch.object(CoreHandler, "check_permissions", check_permissions)
    )
    stack.enter_context(
        patch.object(
            CoreHandler, "check_multiple_permissions", check_multiple_permissions
        )
    )
    return stack


@pytest.mark.django_db(transaction=True)
def test_generate_values_api_requires_row_update_permission(
    data_fixture, api_client, ai_setup
):
    user, table, source, field, rows = ai_setup
    token = data_fixture.generate_token(user)
    url = reverse(
        "api:ai_field:async_generate_ai_field_values", kwargs={"field_id": field.id}
    )

    with _deny_row_updates():
        response = api_client.post(
            url,
            {"row_ids": [rows[0].id]},
            format="json",
            HTTP_AUTHORIZATION=f"JWT {token}",
        )
    assert response.status_code == HTTP_401_UNAUTHORIZED
    assert response.json()["error"] == "PERMISSION_DENIED"
    assert not GenerateAIValuesJob.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_generate_job_requires_row_update_permission(data_fixture, ai_setup):
    user, table, source, field, rows = ai_setup
    view = data_fixture.create_grid_view(user=user, table=table)

    with _deny_row_updates():
        with pytest.raises(PermissionDenied):
            JobHandler().create_and_start_job(
                user, "generate_ai_values", sync=True, field_id=field.id
            )
        with pytest.raises(PermissionDenied):
            JobHandler().create_and_start_job(
                user,
                "generate_ai_values",
                sync=True,
                field_id=field.id,
                view_id=view.id,
            )

    # Without the restriction the same request works.
    job = JobHandler().create_and_start_job(
        user, "generate_ai_values", sync=True, field_id=field.id, view_id=view.id
    )
    assert job.state == "finished"


@pytest.mark.django_db(transaction=True)
def test_running_generate_job_requires_row_update_permission(data_fixture, ai_setup):
    user, table, source, field, rows = ai_setup
    job = JobHandler().create_and_start_job(
        user, "generate_ai_values", sync=True, field_id=field.id, row_ids=[rows[0].id]
    )

    with _deny_row_updates():
        with pytest.raises(PermissionDenied):
            job_type_registry.get("generate_ai_values").run(job, Progress(100))
