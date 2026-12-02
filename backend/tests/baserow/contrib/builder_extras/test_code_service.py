import pytest

from baserow.contrib.builder_extras.models import (
    CORE_CODE_SERVICE_CODE_MAX_LENGTH,
    CoreCodeService,
    CoreCodeServiceInjection,
)
from baserow.contrib.builder_extras.service_types import CoreCodeServiceType
from baserow.core.code_runner.exceptions import (
    CodeRunnerExecutionError,
    CodeRunnerImproperlyConfigured,
    CodeRunnerResultError,
)
from baserow.core.code_runner.registries import CodeRunnerType
from baserow.core.registries import ImportExportConfig
from baserow.core.services.exceptions import (
    ServiceImproperlyConfiguredDispatchException,
    UnexpectedDispatchException,
)
from baserow.core.services.handler import ServiceHandler
from baserow.core.services.registries import service_type_registry
from baserow.test_utils.pytest_conftest import FakeDispatchContext


class FakeRunner(CodeRunnerType):
    type = "fake_runner"
    error = None

    def run(self, context_data, code):
        if self.error:
            raise self.error
        return {"context": context_data, "code": code}


@pytest.fixture
def fake_runner(mutable_code_runner_type_registry, settings):
    runner = FakeRunner()
    mutable_code_runner_type_registry.register(runner)
    settings.ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE = FakeRunner.type
    return runner


def test_service_type_is_registered():
    assert service_type_registry.get("code").model_class is CoreCodeService
    assert CORE_CODE_SERVICE_CODE_MAX_LENGTH == 4096


@pytest.mark.django_db
def test_dispatch_resolves_injections_into_context(data_fixture, fake_runner):
    service = data_fixture.create_core_code_service(code="function main() {}")
    CoreCodeServiceInjection.objects.create(
        service=service, name="a", formula={"formula": "get('x')", "mode": "simple"}
    )
    CoreCodeServiceInjection.objects.create(
        service=service, name="b", formula={"formula": "'hi'", "mode": "simple"}
    )

    result = service.get_type().dispatch(
        service, FakeDispatchContext(context={"x": [1, 2]})
    )

    assert result.data == {
        "context": {"a": [1, 2], "b": "hi"},
        "code": "function main() {}",
    }


@pytest.mark.django_db
@pytest.mark.parametrize(
    "error,expected",
    [
        (
            CodeRunnerImproperlyConfigured("nope"),
            ServiceImproperlyConfiguredDispatchException,
        ),
        (CodeRunnerResultError("bad"), ServiceImproperlyConfiguredDispatchException),
        (CodeRunnerExecutionError("boom"), UnexpectedDispatchException),
    ],
)
def test_dispatch_error_mapping(data_fixture, fake_runner, error, expected):
    service = data_fixture.create_core_code_service(code="x")
    fake_runner.error = error
    try:
        with pytest.raises(expected) as exc:
            service.get_type().dispatch(service, FakeDispatchContext())
        assert str(error) in str(exc.value)
    finally:
        fake_runner.error = None


@pytest.mark.django_db
def test_dispatch_without_configured_runner(data_fixture, settings):
    settings.ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE = ""
    service = data_fixture.create_core_code_service(code="x")
    with pytest.raises(ServiceImproperlyConfiguredDispatchException):
        service.get_type().dispatch(service, FakeDispatchContext())


@pytest.mark.django_db
def test_create_and_update_replace_injections(data_fixture):
    user = data_fixture.create_user()
    service_type = CoreCodeServiceType()
    service = ServiceHandler().create_service(
        service_type,
        code="a",
        injections=[
            {"name": "one", "formula": {"formula": "'1'", "mode": "simple"}},
            {"name": "two", "formula": {"formula": "'2'", "mode": "simple"}},
        ],
    )
    assert [i.name for i in service.injections.all()] == ["one", "two"]

    updated = ServiceHandler().update_service(
        service_type,
        service,
        injections=[{"name": "three", "formula": {"formula": "'3'"}}],
    )
    assert [i.name for i in updated.service.injections.all()] == ["three"]
    assert user  # the user fixture is only needed for the workspace-less handler


@pytest.mark.django_db
def test_export_prepared_values_has_injections(data_fixture):
    service = data_fixture.create_core_code_service(code="x")
    CoreCodeServiceInjection.objects.create(
        service=service, name="a", formula={"formula": "'1'", "mode": "simple"}
    )
    values = service.get_type().export_prepared_values(service)
    assert values["code"] == "x"
    assert [i["name"] for i in values["injections"]] == ["a"]


@pytest.mark.django_db
def test_import_export_rewrites_formulas(data_fixture):
    service = data_fixture.create_core_code_service(code="x")
    CoreCodeServiceInjection.objects.create(
        service=service,
        name="a",
        formula={"formula": "get('data_source.1.field_1')", "mode": "simple"},
    )
    service = ServiceHandler().get_service(service.id)
    service_type = service.get_type()
    serialized = service_type.export_serialized(service)
    assert serialized["code"] == "x"
    assert serialized["injections"][0]["name"] == "a"

    imported = service_type.import_serialized(
        None,
        serialized,
        {"workspace_id": 0, "builder_data_sources": {1: 2}},
        import_export_config=ImportExportConfig(include_permission_data=False),
        import_formula=lambda formula, mapping, **kwargs: {
            **formula,
            "formula": formula["formula"].replace("data_source.1", "data_source.2"),
        },
    )
    injection = imported.injections.get()
    assert injection.name == "a"
    assert injection.formula["formula"] == "get('data_source.2.field_1')"


@pytest.mark.django_db
def test_generate_schema(data_fixture):
    service = data_fixture.create_core_code_service(
        code="x", sample_data={"data": {"message": "hi", "n": 1}}
    )
    schema = service.get_type().generate_schema(service)
    assert schema["title"] == f"Code{service.id}Schema"
    assert set(schema["properties"]) == {"message", "n"}
    assert service.get_type().extract_properties(service, ["message", "x"]) == [
        "message"
    ]


@pytest.mark.django_db
def test_configuration_errors(data_fixture):
    service = data_fixture.create_core_code_service(code="")
    assert service.get_type().get_configuration_errors(service) == {"code": "required"}
