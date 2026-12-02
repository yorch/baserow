from django.apps import AppConfig


class ExportTypesConfig(AppConfig):
    name = "baserow.contrib.export_types"
    label = "export_types"

    def ready(self):
        from baserow.contrib.database.export.registries import table_exporter_registry
        from baserow.core.registries import plugin_registry

        from .exporter_types import (
            ExcelTableExporter,
            FileTableExporter,
            JsonTableExporter,
            XmlTableExporter,
        )
        from .plugins import ExportTypesPlugin

        table_exporter_registry.register(JsonTableExporter())
        table_exporter_registry.register(XmlTableExporter())
        table_exporter_registry.register(ExcelTableExporter())
        table_exporter_registry.register(FileTableExporter())

        plugin_registry.register(ExportTypesPlugin())
