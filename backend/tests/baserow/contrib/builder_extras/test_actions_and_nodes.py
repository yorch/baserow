import pytest

from baserow.contrib.automation.nodes.registries import automation_node_type_registry
from baserow.contrib.builder.workflow_actions.registries import (
    builder_workflow_action_type_registry,
)
from baserow.core.services.exceptions import (
    ServiceImproperlyConfiguredDispatchException,
)


@pytest.mark.parametrize("type_name", ["code", "xls_file_reader"])
def test_types_registered(type_name):
    assert (
        builder_workflow_action_type_registry.get(type_name).service_type == type_name
    )
    assert automation_node_type_registry.get(type_name).service_type == type_name


@pytest.mark.django_db
def test_code_action_refuses_untrusted_builder(data_fixture):
    page = data_fixture.create_builder_page()
    action = data_fixture.create_core_code_workflow_action(page=page)
    page.builder.untrusted_content = True
    page.builder.save()
    action.refresh_from_db()

    with pytest.raises(ServiceImproperlyConfiguredDispatchException) as exc:
        action.get_type().dispatch(action, None)
    assert str(exc.value) == (
        "Custom code is disabled until the application content is trusted."
    )


@pytest.mark.django_db
def test_code_action_import_report_entry(data_fixture):
    page = data_fixture.create_builder_page()
    action = data_fixture.create_core_code_workflow_action(page=page)
    assert action.get_type().get_import_report_entry(action) == {
        "type": "builder_code_action",
        "id": action.id,
        "page_id": page.id,
        "page_name": page.name,
        "element_id": None,
    }


@pytest.mark.django_db
def test_code_node_refuses_untrusted_workflow(data_fixture):
    user = data_fixture.create_user()
    workflow = data_fixture.create_automation_workflow(user=user)
    node = data_fixture.create_automation_node(
        user=user, workflow=workflow, type="code"
    )
    workflow.untrusted_content = True
    workflow.save()
    node.refresh_from_db()

    with pytest.raises(ServiceImproperlyConfiguredDispatchException) as exc:
        node.get_type().dispatch(node, None)
    assert str(exc.value) == (
        "Custom code is disabled until the workflow content is trusted."
    )


@pytest.mark.django_db
def test_code_node_import_report_entry(data_fixture):
    user = data_fixture.create_user()
    workflow = data_fixture.create_automation_workflow(user=user)
    node = data_fixture.create_automation_node(
        user=user, workflow=workflow, type="code"
    )
    assert node.get_type().get_import_report_entry(node) == {
        "type": "automation_code_node",
        "id": node.id,
        "label": node.label,
        "workflow_id": workflow.id,
    }


@pytest.mark.django_db
def test_xls_node_and_action_can_be_created(data_fixture):
    user = data_fixture.create_user()
    node = data_fixture.create_automation_node(user=user, type="xls_file_reader")
    assert node.service.specific.first_line_is_header is True
    action = data_fixture.create_core_xls_file_reader_workflow_action()
    assert action.service.specific.get_type().type == "xls_file_reader"
