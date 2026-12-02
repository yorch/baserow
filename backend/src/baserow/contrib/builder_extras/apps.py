from django.apps import AppConfig
from django.conf import settings


class BuilderExtrasConfig(AppConfig):
    name = "baserow.contrib.builder_extras"

    def ready(self):
        from baserow.contrib.automation.nodes.registries import (
            automation_node_type_registry,
        )
        from baserow.contrib.builder.api.preview.extra_urls import (
            EXTRA_PREVIEW_URLPATTERNS,
        )
        from baserow.contrib.builder.elements.registries import element_type_registry
        from baserow.contrib.builder.workflow_actions.registries import (
            builder_workflow_action_type_registry,
        )
        from baserow.contrib.database.webhooks.registries import (
            webhook_event_type_registry,
        )
        from baserow.core.code_runner.registries import code_runner_type_registry
        from baserow.core.registries import plugin_registry
        from baserow.core.services.registries import service_type_registry

        from .action_types import (
            CoreCodeActionNodeType,
            CoreCodeActionType,
            CoreXLSFileReaderActionNodeType,
            CoreXLSFileReaderActionType,
        )
        from .application_types import extend_builder_application_type
        from .code_runner_types import WasmtimeQuickJSCodeRunnerType
        from .element_types import (
            FileInputElementType,
            GraphElementType,
            HTMLElementType,
        )
        from .plugins import BuilderExtrasPlugin
        from .service_types import CoreCodeServiceType, CoreXLSFileReaderServiceType
        from .webhook_event_types import RowsEnterViewEventType

        plugin_registry.register(BuilderExtrasPlugin())

        # The code runner, and everything that depends on it, is only available when
        # a default code runner type is configured.
        if getattr(settings, "ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE", ""):
            code_runner_type_registry.register(WasmtimeQuickJSCodeRunnerType())
            service_type_registry.register(CoreCodeServiceType())
            builder_workflow_action_type_registry.register(CoreCodeActionType())
            automation_node_type_registry.register(CoreCodeActionNodeType())

        service_type_registry.register(CoreXLSFileReaderServiceType())
        builder_workflow_action_type_registry.register(CoreXLSFileReaderActionType())
        automation_node_type_registry.register(CoreXLSFileReaderActionNodeType())

        element_type_registry.register(HTMLElementType())
        element_type_registry.register(GraphElementType())
        element_type_registry.register(FileInputElementType())

        extend_builder_application_type()
        EXTRA_PREVIEW_URLPATTERNS.append(
            "baserow.contrib.builder_extras.api.urls.preview_urlpatterns"
        )

        webhook_event_type_registry.register(RowsEnterViewEventType())
