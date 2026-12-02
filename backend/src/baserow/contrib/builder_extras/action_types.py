from typing import Dict

from django.utils.translation import gettext_lazy as _

from baserow.contrib.automation.nodes.node_types import AutomationActionNodeType
from baserow.contrib.builder.workflow_actions.workflow_action_types import (
    BuilderWorkflowServiceActionType,
)
from baserow.core.import_export.untrusted_content import UntrustedContentTypeMixin
from baserow.core.services.exceptions import (
    ServiceImproperlyConfiguredDispatchException,
)

from .models import (
    CoreCodeActionNode,
    CoreCodeWorkflowAction,
    CoreXLSFileReaderActionNode,
    CoreXLSFileReaderWorkflowAction,
)
from .service_types import CoreCodeServiceType, CoreXLSFileReaderServiceType


class CoreCodeActionType(UntrustedContentTypeMixin, BuilderWorkflowServiceActionType):
    type = "code"
    model_class = CoreCodeWorkflowAction
    service_type = CoreCodeServiceType.type

    def get_import_report_entry(self, instance):
        return {
            "type": "builder_code_action",
            "id": instance.id,
            "page_id": instance.page_id,
            "page_name": instance.page.name,
            "element_id": instance.element_id,
        }

    def dispatch(self, workflow_action, dispatch_context):
        if workflow_action.page.builder.untrusted_content:
            raise ServiceImproperlyConfiguredDispatchException(
                "Custom code is disabled until the application content is trusted."
            )
        return super().dispatch(workflow_action, dispatch_context)

    def get_pytest_params(self, pytest_data_fixture) -> Dict[str, int]:
        service = pytest_data_fixture.create_core_code_service()
        return {"service": service}


class CoreXLSFileReaderActionType(BuilderWorkflowServiceActionType):
    type = "xls_file_reader"
    model_class = CoreXLSFileReaderWorkflowAction
    service_type = CoreXLSFileReaderServiceType.type

    def get_pytest_params(self, pytest_data_fixture) -> Dict[str, int]:
        service = pytest_data_fixture.create_core_xls_file_reader_service()
        return {"service": service}


class CoreCodeActionNodeType(UntrustedContentTypeMixin, AutomationActionNodeType):
    display_name = _("Code")
    type = "code"
    model_class = CoreCodeActionNode
    service_type = CoreCodeServiceType.type

    def get_import_report_entry(self, instance):
        return {
            "type": "automation_code_node",
            "id": instance.id,
            "label": instance.label,
            "workflow_id": instance.workflow_id,
        }

    def dispatch(self, automation_node, dispatch_context):
        if automation_node.workflow.untrusted_content:
            raise ServiceImproperlyConfiguredDispatchException(
                "Custom code is disabled until the workflow content is trusted."
            )
        return super().dispatch(automation_node, dispatch_context)


class CoreXLSFileReaderActionNodeType(AutomationActionNodeType):
    display_name = _("Read an XLS file")
    type = "xls_file_reader"
    model_class = CoreXLSFileReaderActionNode
    service_type = CoreXLSFileReaderServiceType.type
