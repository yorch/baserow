from typing import Any, Dict, List, Optional
from zipfile import ZipFile

from django.core.files.storage import Storage

from baserow.contrib.builder.models import Builder
from baserow.core.deferred_callbacks import deferred_callback_context
from baserow.core.registries import (
    ApplicationType,
    ImportExportConfig,
    application_type_registry,
)
from baserow.core.storage import ExportZipFile
from baserow.core.utils import ChildProgressBuilder

from .models import BuilderCustomCode, BuilderCustomScript

SCRIPT_EXPORT_FIELDS = ("type", "url", "load_type", "crossorigin")


class CustomCodeBuilderApplicationTypeMixin:
    """
    Adds the custom CSS, JS, head HTML and the external scripts to a builder
    application type. It's applied on top of the registered builder application type.
    """

    @property
    def serializer_field_names(self):
        return [*super().serializer_field_names, "scripts", "custom_code", "head_html"]

    @property
    def public_serializer_field_names(self):
        return [
            *super().public_serializer_field_names,
            "scripts",
            "custom_code",
            "has_head_html",
        ]

    @property
    def request_serializer_field_names(self):
        return [
            *super().request_serializer_field_names,
            "scripts",
            "custom_code",
            "head_html",
        ]

    @property
    def serializer_field_overrides(self):
        from .api.serializers import (
            BuilderCustomCodeSerializer,
            BuilderCustomScriptSerializer,
            HeadHTMLField,
        )

        return {
            **super().serializer_field_overrides,
            "scripts": BuilderCustomScriptSerializer(
                many=True,
                required=False,
                help_text="The external scripts and stylesheets of the application.",
            ),
            "custom_code": BuilderCustomCodeSerializer(
                required=False,
                help_text="The custom CSS and JavaScript of the application.",
            ),
            "head_html": HeadHTMLField(
                help_text="Custom HTML added to the head of the published pages."
            ),
        }

    @property
    def public_serializer_field_overrides(self):
        from .api.serializers import (
            HasHeadHTMLField,
            PublicBuilderCustomCodeSerializer,
            PublicBuilderCustomScriptSerializer,
        )

        overrides = {**self.serializer_field_overrides}
        overrides.pop("head_html")
        return {
            **overrides,
            "scripts": PublicBuilderCustomScriptSerializer(many=True, read_only=True),
            "custom_code": PublicBuilderCustomCodeSerializer(read_only=True),
            "has_head_html": HasHeadHTMLField(),
        }

    def _get_base_enhanced_queryset(self, queryset):
        queryset = super()._get_base_enhanced_queryset(queryset)
        return queryset.select_related("custom_code").prefetch_related("scripts")

    @staticmethod
    def _apply_custom_code(builder: Builder, values: Dict[str, Any]):
        if "scripts" in values:
            builder.scripts.all().delete()
            BuilderCustomScript.objects.bulk_create(
                [
                    BuilderCustomScript(
                        builder=builder,
                        order=index,
                        type=script["type"],
                        url=script.get("url", ""),
                        load_type=script.get("load_type", ""),
                        crossorigin=script.get("crossorigin", ""),
                    )
                    for index, script in enumerate(values["scripts"] or [])
                ]
            )

        custom_code_values = values.get("custom_code") or {}
        update_fields = [key for key in ("css", "js") if key in custom_code_values]
        if "head_html" in values:
            update_fields.append("html")
            custom_code_values = {**custom_code_values, "html": values["head_html"]}

        if update_fields:
            custom_code = builder.custom_code
            for key in update_fields:
                setattr(custom_code, key, custom_code_values[key])
            custom_code.save(update_fields=update_fields)

    def after_create(self, instance, values):
        super().after_create(instance, values)
        self._apply_custom_code(instance, values)

    def after_update(self, instance, values):
        super().after_update(instance, values)
        self._apply_custom_code(instance, values)

    def export_serialized(
        self,
        builder: Builder,
        import_export_config: ImportExportConfig,
        files_zip: Optional[ExportZipFile] = None,
        storage: Optional[Storage] = None,
        progress_builder: Optional[ChildProgressBuilder] = None,
        cache: Optional[Dict[str, Any]] = None,
    ):
        serialized = super().export_serialized(
            builder,
            import_export_config,
            files_zip=files_zip,
            storage=storage,
            progress_builder=progress_builder,
            cache=cache,
        )
        custom_code = builder.custom_code
        serialized["scripts"] = [
            {field: getattr(script, field) for field in SCRIPT_EXPORT_FIELDS}
            for script in builder.scripts.all()
        ]
        serialized["custom_code"] = {
            "css": custom_code.css,
            "js": custom_code.js,
            "html": custom_code.html,
        }
        return serialized

    @deferred_callback_context()
    def import_serialized(
        self,
        workspace,
        serialized_values: Dict[str, Any],
        import_export_config: ImportExportConfig,
        id_mapping: Dict[str, Any],
        files_zip: Optional[ZipFile] = None,
        storage: Optional[Storage] = None,
        progress_builder: Optional[ChildProgressBuilder] = None,
        cache: Optional[Dict[str, Any]] = None,
    ):
        if cache is None:
            cache = {}

        scripts: List[Dict[str, Any]] = serialized_values.pop("scripts", None) or []
        custom_code: Dict[str, Any] = serialized_values.pop("custom_code", None) or {}
        html = custom_code.get("html", "")
        if not isinstance(html, str):
            raise ValueError("Custom HTML must be a string.")

        application = super().import_serialized(
            workspace,
            serialized_values,
            import_export_config,
            id_mapping,
            files_zip=files_zip,
            storage=storage,
            progress_builder=progress_builder,
            cache=cache,
        )
        builder = (
            application.specific if hasattr(application, "specific") else application
        )

        css = custom_code.get("css", "") or ""
        js = custom_code.get("js", "") or ""
        stored = builder.custom_code
        stored.css, stored.js, stored.html = css, js, html
        stored.save()

        created_scripts = BuilderCustomScript.objects.bulk_create(
            [
                BuilderCustomScript(
                    builder=builder,
                    order=index,
                    type=script.get("type", BuilderCustomScript.TYPES.JAVASCRIPT),
                    url=script.get("url", ""),
                    load_type=script.get("load_type", ""),
                    crossorigin=script.get("crossorigin", ""),
                )
                for index, script in enumerate(scripts)
            ]
        )

        report = cache.setdefault("import_report", [])
        for kind, value in (
            ("custom_css", css),
            ("custom_js", js),
            ("custom_html", html),
        ):
            if value.strip():
                report.append({"type": kind})
        for script in created_scripts:
            if script.url:
                report.append(
                    {
                        "type": "external_stylesheet"
                        if script.type == BuilderCustomScript.TYPES.STYLESHEET
                        else "external_script",
                        "id": script.id,
                        "url": script.url,
                    }
                )
        return application


def extend_builder_application_type():
    """
    Replaces the registered builder application type by the same type extended with
    the custom code behaviour. Calling it twice is a no-op.
    """

    existing = application_type_registry.get("builder")
    if isinstance(existing, CustomCodeBuilderApplicationTypeMixin):
        return existing

    extended_class = type(
        existing.__class__.__name__,
        (CustomCodeBuilderApplicationTypeMixin, existing.__class__),
        {"__module__": __name__},
    )
    application_type_registry.unregister("builder")
    instance = extended_class()
    application_type_registry.register(instance)
    return instance


__all__ = [
    "ApplicationType",
    "BuilderCustomCode",
    "CustomCodeBuilderApplicationTypeMixin",
    "extend_builder_application_type",
]
