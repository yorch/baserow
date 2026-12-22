from typing import Any
from unittest.mock import patch

from django.test import override_settings
from django.urls import reverse

import pytest

from baserow.contrib.ai_field.handler import AIFieldHandler
from baserow.contrib.ai_field.models import AIField
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.core.exceptions import PermissionDenied
from baserow.core.jobs.handler import JobHandler
from baserow.core.jobs.models import Job
from baserow.core.jobs.registries import job_type_registry
from baserow.core.utils import Progress


def _create_ai_field(user, table, source, **kwargs):
    values: dict[str, Any] = {
        "name": "AI",
        "ai_generative_ai_type": "test_generative_ai",
        "ai_generative_ai_model": "test_1",
        "ai_output_type": "text",
        "ai_prompt": f"concat('Hello ', get('fields.field_{source.id}'))",
    }
    values.update(kwargs)
    return FieldHandler().create_field(user, table, "ai", **values)


@pytest.fixture
def scene(data_fixture):
    data_fixture.register_fake_generate_ai_type()
    admin = data_fixture.create_user(first_name="Admin")
    viewer = data_fixture.create_user(first_name="Viewer")
    editor = data_fixture.create_user(first_name="Editor")
    workspace = data_fixture.create_workspace(
        custom_permissions=[
            (admin, "ADMIN"),
            (viewer, "VIEWER"),
            (editor, "EDITOR"),
        ]
    )
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database)
    source = data_fixture.create_text_field(table=table, name="Name")
    field = _create_ai_field(admin, table, source)
    model = table.get_model()
    rows = [model.objects.create(**{f"field_{source.id}": value}) for value in "ab"]
    return {
        "admin": admin,
        "viewer": viewer,
        "editor": editor,
        "workspace": workspace,
        "table": table,
        "field": field,
        "row": rows[0],
        "rows": rows,
    }


def _generate_url(field):
    return reverse(
        "api:ai_field:async_generate_ai_field_values",
        kwargs={"field_id": field.id},
    )


def _post(api_client, data_fixture, user, field, row):
    token = data_fixture.generate_token(user)
    return api_client.post(
        _generate_url(field),
        {"row_ids": [row.id]},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )


@pytest.mark.django_db(transaction=True)
def test_viewer_can_not_generate_ai_values(data_fixture, api_client, scene):
    response = _post(
        api_client, data_fixture, scene["viewer"], scene["field"], scene["row"]
    )

    assert response.status_code == 401
    assert response.json()["error"] == "PERMISSION_DENIED"
    assert Job.objects.count() == 0


@pytest.mark.django_db(transaction=True)
def test_read_only_ai_field_can_not_generate_values(data_fixture, api_client, scene):
    AIField.objects.filter(id=scene["field"].id).update(read_only=True)

    response = _post(
        api_client, data_fixture, scene["editor"], scene["field"], scene["row"]
    )

    assert response.status_code == 400
    assert response.json() == {
        "error": "ERROR_AI_FIELD_READ_ONLY",
        "detail": "Values cannot be generated for an AI field marked as read-only.",
    }
    assert Job.objects.count() == 0


@pytest.mark.django_db(transaction=True)
def test_editor_can_generate_ai_values(data_fixture, api_client, scene):
    response = _post(
        api_client, data_fixture, scene["editor"], scene["field"], scene["row"]
    )

    assert response.status_code == 202, response.json()
    assert response.json()["type"] == "generate_ai_values"


@pytest.mark.django_db(transaction=True)
@override_settings(BASEROW_AI_FIELD_MAX_CONCURRENT_GENERATIONS=1)
def test_refused_value_counts_progress_once(scene):
    job = JobHandler().create_and_start_job(
        scene["admin"], "generate_ai_values", sync=True, field_id=scene["field"].id
    )
    progress = Progress(len(scene["rows"]))

    with patch.object(
        AIFieldHandler, "update_generated_value", side_effect=PermissionDenied()
    ):
        with pytest.raises(PermissionDenied):
            job_type_registry.get("generate_ai_values").run(job, progress)

    # The refusal stops the job after one row: on_error already counts that row, so
    # it must not be counted twice.
    assert progress.progress == 1
