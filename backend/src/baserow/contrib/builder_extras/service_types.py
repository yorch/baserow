import io
from datetime import date, datetime, time
from typing import Any, Dict, Generator, List, Optional

from genson import SchemaBuilder
from rest_framework import serializers

from baserow.contrib.integrations.core.service_types import CoreServiceType
from baserow.core.code_runner.exceptions import (
    CodeRunnerExecutionError,
    CodeRunnerImproperlyConfigured,
    CodeRunnerResultError,
)
from baserow.core.code_runner.registries import get_code_runner
from baserow.core.formula.types import BaserowFormulaObject
from baserow.core.formula.validator import (
    ensure_file,
    ensure_json_serializable,
    ensure_string,
)
from baserow.core.registry import Instance
from baserow.core.services.dispatch_context import DispatchContext
from baserow.core.services.exceptions import (
    ServiceImproperlyConfiguredDispatchException,
    UnexpectedDispatchException,
)
from baserow.core.services.registries import DispatchTypes, ListServiceTypeMixin
from baserow.core.services.types import DispatchResult, FormulaToResolve, ServiceDict

from .models import (
    CORE_CODE_SERVICE_CODE_MAX_LENGTH,
    CoreCodeService,
    CoreCodeServiceInjection,
    CoreXLSFileReaderService,
)

XLS_MAGIC_BYTES = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


class CoreCodeServiceType(CoreServiceType):
    type = "code"
    model_class = CoreCodeService
    dispatch_types = [DispatchTypes.ACTION]

    allowed_fields = ["code"]
    serializer_field_names = ["code", "injections"]
    request_serializer_field_names = ["code", "injections"]

    class SerializedDict(ServiceDict):
        code: str
        injections: List[Dict[str, Any]]

    @property
    def serializer_field_overrides(self):
        from .api.serializers import CoreCodeServiceInjectionSerializer

        return {
            "code": serializers.CharField(
                required=False,
                allow_blank=True,
                max_length=CORE_CODE_SERVICE_CODE_MAX_LENGTH,
                help_text=CoreCodeService._meta.get_field("code").help_text,
            ),
            "injections": CoreCodeServiceInjectionSerializer(
                many=True,
                required=False,
                help_text="The values injected in the context of the code.",
            ),
        }

    def enhance_queryset(self, queryset):
        return super().enhance_queryset(queryset).prefetch_related("injections")

    def after_create(self, instance: CoreCodeService, values: Dict):
        if "injections" in values:
            instance.injections.all().delete()
            CoreCodeServiceInjection.objects.bulk_create(
                [
                    CoreCodeServiceInjection(
                        service=instance,
                        name=injection["name"],
                        formula=injection.get("formula", ""),
                    )
                    for injection in values["injections"]
                ]
            )

    def after_update(self, instance, values, changes):
        return self.after_create(instance, values)

    def export_prepared_values(self, instance: CoreCodeService) -> dict[str, Any]:
        values = super().export_prepared_values(instance)
        values["injections"] = [
            {"name": injection.name, "formula": injection.formula}
            for injection in instance.injections.all()
        ]
        return values

    def formula_generator(
        self, service: CoreCodeService
    ) -> Generator[str | Instance, str, None]:
        yield from super().formula_generator(service)
        for injection in service.injections.all():
            new_formula = yield BaserowFormulaObject.to_formula(injection.formula)
            if new_formula is not None:
                injection.formula = new_formula
                yield injection

    def serialize_property(
        self,
        service: CoreCodeService,
        prop_name: str,
        import_export_config=None,
        files_zip=None,
        storage=None,
        cache=None,
    ):
        if prop_name == "injections":
            return [
                {"name": injection.name, "formula": injection.formula}
                for injection in service.injections.all()
            ]
        return super().serialize_property(
            service,
            prop_name,
            import_export_config=import_export_config,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
        )

    def create_instance_from_serialized(
        self,
        serialized_values,
        id_mapping,
        files_zip=None,
        storage=None,
        cache=None,
        **kwargs,
    ):
        injections = serialized_values.pop("injections", None) or []
        service = super().create_instance_from_serialized(
            serialized_values,
            id_mapping,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
            **kwargs,
        )
        CoreCodeServiceInjection.objects.bulk_create(
            [
                CoreCodeServiceInjection(
                    service=service,
                    name=injection["name"],
                    formula=injection.get("formula") or {},
                )
                for injection in injections
            ]
        )
        return service

    def formulas_to_resolve(self, service: CoreCodeService) -> list[FormulaToResolve]:
        return [
            FormulaToResolve(
                f"injection:{injection.name}",
                injection.formula,
                ensure_json_serializable,
                f"injection '{injection.name}'",
            )
            for injection in service.injections.all()
        ]

    def dispatch_data(
        self,
        service: CoreCodeService,
        resolved_values: Dict[str, Any],
        dispatch_context: DispatchContext,
    ) -> Any:
        context = {
            key.removeprefix("injection:"): value
            for key, value in resolved_values.items()
        }
        try:
            return get_code_runner().run(context, service.code)
        except (CodeRunnerImproperlyConfigured, CodeRunnerResultError) as exc:
            raise ServiceImproperlyConfiguredDispatchException(str(exc)) from exc
        except CodeRunnerExecutionError as exc:
            raise UnexpectedDispatchException(str(exc)) from exc

    def dispatch_transform(self, data: Any) -> DispatchResult:
        return DispatchResult(data=data)

    def get_schema_name(self, service: CoreCodeService) -> str:
        return f"Code{service.id}Schema"

    def generate_schema(
        self,
        service: CoreCodeService,
        allowed_fields: Optional[List[str]] = None,
    ) -> Optional[Dict[str, Any]]:
        if not service.sample_data or "data" not in service.sample_data:
            return None
        schema_builder = SchemaBuilder()
        schema_builder.add_object(service.sample_data["data"])
        schema = schema_builder.to_schema()
        if allowed_fields is not None and "properties" in schema:
            schema["properties"] = {
                key: value
                for key, value in schema["properties"].items()
                if key in allowed_fields
            }
        return {**schema, "title": self.get_schema_name(service)}

    def get_configuration_errors(self, service: CoreCodeService) -> dict[str, str]:
        if not (service.code or "").strip():
            return {"code": "required"}
        return {}


def _cell_to_string(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


class CoreXLSFileReaderServiceType(ListServiceTypeMixin, CoreServiceType):
    type = "xls_file_reader"
    model_class = CoreXLSFileReaderService
    dispatch_types = [DispatchTypes.DATA, DispatchTypes.ACTION]

    allowed_fields = ["file", "sheet_name", "first_line_is_header"]
    serializer_field_names = ["file", "sheet_name", "first_line_is_header"]
    simple_formula_fields = ["file", "sheet_name"]

    class SerializedDict(ServiceDict):
        file: str
        sheet_name: str
        first_line_is_header: bool

    @property
    def serializer_field_overrides(self):
        from baserow.core.formula.serializers import FormulaSerializerField

        model = CoreXLSFileReaderService
        return {
            "file": FormulaSerializerField(
                help_text=model._meta.get_field("file").help_text, required=False
            ),
            "sheet_name": FormulaSerializerField(
                help_text=model._meta.get_field("sheet_name").help_text,
                required=False,
            ),
            "first_line_is_header": serializers.BooleanField(
                help_text=model._meta.get_field("first_line_is_header").help_text,
                required=False,
            ),
        }

    def get_schema_name(self, service: CoreXLSFileReaderService) -> str:
        return f"XLSFileReader{service.id}Schema"

    def generate_schema(
        self,
        service: CoreXLSFileReaderService,
        allowed_fields: Optional[List[str]] = None,
    ) -> Optional[Dict[str, Any]]:
        if (
            service.sample_data
            and "data" in service.sample_data
            and "results" in service.sample_data["data"]
            and (allowed_fields is None or "items" in allowed_fields)
        ):
            schema_builder = SchemaBuilder()
            schema_builder.add_object(service.sample_data["data"]["results"])
            schema = schema_builder.to_schema()
            if "items" in schema:
                return {**schema, "title": self.get_schema_name(service)}
        return None

    def get_configuration_errors(
        self, service: CoreXLSFileReaderService
    ) -> dict[str, str]:
        if not (service.file or {}).get("formula", "").strip():
            return {"file": "required"}
        return {}

    def formulas_to_resolve(
        self, service: CoreXLSFileReaderService
    ) -> list[FormulaToResolve]:
        formulas = [
            FormulaToResolve("file", service.file, ensure_file, "'file' property")
        ]
        if (service.sheet_name or {}).get("formula", "").strip():
            formulas.append(
                FormulaToResolve(
                    "sheet_name",
                    service.sheet_name,
                    ensure_string,
                    "'sheet_name' property",
                )
            )
        return formulas

    def dispatch_data(
        self,
        service: CoreXLSFileReaderService,
        resolved_values: Dict[str, Any],
        dispatch_context: DispatchContext,
    ) -> Any:
        content = resolved_values["file"].read_bytes()
        rows = self.read_rows(content, resolved_values.get("sheet_name") or None)
        return {
            "results": self.rows_to_dicts(rows, service.first_line_is_header),
            "has_next_page": False,
        }

    def dispatch_transform(self, data: Any) -> DispatchResult:
        return DispatchResult(data=data)

    def read_rows(self, content: bytes, sheet_name: str | None) -> list[list[str]]:
        if content.startswith(XLS_MAGIC_BYTES):
            return self._read_xls(content, sheet_name)
        return self._read_xlsx(content, sheet_name)

    def _missing_sheet(self, sheet_name: str):
        return ServiceImproperlyConfiguredDispatchException(
            f'The sheet "{sheet_name}" does not exist.'
        )

    def _read_xlsx(self, content: bytes, sheet_name: str | None) -> list[list[str]]:
        from openpyxl import load_workbook

        try:
            workbook = load_workbook(
                io.BytesIO(content), read_only=True, data_only=True
            )
        except Exception as exc:
            raise ServiceImproperlyConfiguredDispatchException(
                f"The XLSX file couldn't be read: {exc}."
            ) from exc

        try:
            if sheet_name:
                if sheet_name not in workbook.sheetnames:
                    raise self._missing_sheet(sheet_name)
                sheet = workbook[sheet_name]
            else:
                if not workbook.sheetnames:
                    return []
                sheet = workbook[workbook.sheetnames[0]]
            return [
                [_cell_to_string(cell) for cell in row]
                for row in sheet.iter_rows(values_only=True)
            ]
        except ServiceImproperlyConfiguredDispatchException:
            raise
        except Exception as exc:
            raise ServiceImproperlyConfiguredDispatchException(
                f"The XLSX file couldn't be read: {exc}."
            ) from exc
        finally:
            workbook.close()

    def _read_xls(self, content: bytes, sheet_name: str | None) -> list[list[str]]:
        import xlrd

        try:
            workbook = xlrd.open_workbook(file_contents=content)
            if sheet_name:
                if sheet_name not in workbook.sheet_names():
                    raise self._missing_sheet(sheet_name)
                sheet = workbook.sheet_by_name(sheet_name)
            else:
                if workbook.nsheets == 0:
                    return []
                sheet = workbook.sheet_by_index(0)
            rows = []
            for row_index in range(sheet.nrows):
                row = []
                for cell in sheet.row(row_index):
                    value = cell.value
                    if cell.ctype == xlrd.XL_CELL_DATE:
                        value = xlrd.xldate.xldate_as_datetime(value, workbook.datemode)
                    elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                        value = bool(value)
                    elif cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
                        value = None
                    row.append(_cell_to_string(value))
                rows.append(row)
            return rows
        except ServiceImproperlyConfiguredDispatchException:
            raise
        except Exception as exc:
            raise ServiceImproperlyConfiguredDispatchException(
                f"The XLS file couldn't be read: {exc}."
            ) from exc

    def rows_to_dicts(
        self, rows: list[list[str]], first_line_is_header: bool
    ) -> list[dict[str, str]]:
        if not rows:
            return []

        def has_values(row):
            return any(value != "" for value in row)

        if first_line_is_header:
            headers = [value.strip() for value in rows[0]]
            body = rows[1:]
        else:
            width = max((len(row) for row in rows), default=0)
            headers = [""] * width
            body = rows

        keys = [header or f"column_{index + 1}" for index, header in enumerate(headers)]
        return [
            {
                key: row[index] if index < len(row) else ""
                for index, key in enumerate(keys)
            }
            for row in body
            if has_values(row)
        ]
