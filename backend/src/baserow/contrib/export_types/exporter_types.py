import json
import tempfile
import time
from typing import Dict, List, Type

from django.conf import settings

import zipstream
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

from baserow.contrib.database.api.export.serializers import (
    BaseExporterOptionsSerializer,
)
from baserow.contrib.database.export.exceptions import ExportJobCanceledException
from baserow.contrib.database.export.file_writer import FileWriter, QuerysetSerializer
from baserow.contrib.database.export.registries import TableExporter
from baserow.contrib.database.fields.field_helpers import prepare_files_for_export
from baserow.contrib.database.views.view_types import GridViewType
from baserow.core.storage import ExportZipFile, get_default_storage

from .api.serializers import (
    ExcelExporterOptionsSerializer,
    FileExporterOptionsSerializer,
    JsonExporterOptionsSerializer,
    XmlExporterOptionsSerializer,
)
from .utils import get_unique_name, safe_xml_tag_name, to_xml_elem


class _GridTableExporter(TableExporter):
    """Shared behaviour: exports a table or a grid view."""

    @property
    def can_export_table(self) -> bool:
        return True

    @property
    def supported_views(self) -> List[str]:
        return [GridViewType.type]


class _NamedColumnsQuerysetSerializer(QuerysetSerializer):
    """
    A queryset serializer that knows the unique output name of every column. The
    names are decided once up front so they're identical for every row.
    """

    can_handle_rich_value = True

    def _build_column_names(self, make_name) -> Dict[str, str]:
        """
        :param make_name: Callable(display_name, database_name, taken_names) that
            returns the unique output name of a column.
        :return: Output names keyed by database column name, in column order.
        """

        names: Dict[str, str] = {}
        taken: Dict[str, bool] = {}
        columns = []
        if self.include_row_id:
            columns.append(("id", "id"))
        for field_object in self.ordered_field_objects:
            columns.append((field_object["name"], field_object["field"].name))
        for database_name, display_name in columns:
            name = make_name(display_name, database_name, taken)
            taken[name] = True
            names[database_name] = name
        return names


# ---------------------------------------------------------------------------
# JSON
# ---------------------------------------------------------------------------


class JsonQuerysetSerializer(_NamedColumnsQuerysetSerializer):
    def write_to_file(self, file_writer: FileWriter, export_charset="utf-8", **kwargs):
        """
        Writes the rows as a JSON array of objects, one row at a time so the whole
        table never has to be held in memory.
        """

        names = self._build_column_names(
            lambda display_name, _, taken: get_unique_name(
                taken, display_name, separator=" "
            )
        )
        file_writer.write("[\n", encoding=export_charset)

        def write_row(row, is_last_row):
            data = {}
            for field_serializer in self.field_serializers:
                database_name, _, value = field_serializer(row)
                data[names[database_name]] = value
            text = json.dumps(data, indent=4, default=str)
            file_writer.write(text + ("" if is_last_row else ",\n"), export_charset)

        file_writer.write_rows(self.queryset, write_row)
        file_writer.write("\n]\n", encoding=export_charset)


class JsonTableExporter(_GridTableExporter):
    type = "json"

    @property
    def file_extension(self) -> str:
        return ".json"

    @property
    def option_serializer_class(self) -> Type[BaseExporterOptionsSerializer]:
        return JsonExporterOptionsSerializer

    @property
    def queryset_serializer_class(self):
        return JsonQuerysetSerializer


# ---------------------------------------------------------------------------
# XML
# ---------------------------------------------------------------------------


class XmlQuerysetSerializer(_NamedColumnsQuerysetSerializer):
    def write_to_file(self, file_writer: FileWriter, export_charset="utf-8", **kwargs):
        """
        Writes the rows as `<rows><row>...</row></rows>`, one row per line.
        """

        def make_name(display_name, database_name, taken):
            tag = safe_xml_tag_name(
                display_name,
                numeric_prefix="field-",
                empty_fallback=database_name.replace("_", "-"),
            )
            return get_unique_name(taken, tag, separator="-")

        names = self._build_column_names(make_name)

        def write(text: str):
            # Characters the charset can't represent become character references,
            # which keeps the document valid for every charset.
            file_writer.write_bytes(text.encode(export_charset, "xmlcharrefreplace"))

        write(f'<?xml version="1.0" encoding="{export_charset}" ?>\n<rows>\n')

        def write_row(row, _):
            elements = []
            for field_serializer in self.field_serializers:
                database_name, _, value = field_serializer(row)
                elements.append(to_xml_elem(names[database_name], value))
            write(f"<row>{''.join(elements)}</row>\n")

        file_writer.write_rows(self.queryset, write_row)
        write("</rows>\n")


class XmlTableExporter(_GridTableExporter):
    type = "xml"

    @property
    def file_extension(self) -> str:
        return ".xml"

    @property
    def option_serializer_class(self) -> Type[BaseExporterOptionsSerializer]:
        return XmlExporterOptionsSerializer

    @property
    def queryset_serializer_class(self):
        return XmlQuerysetSerializer


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------


def _excel_cell(worksheet, value) -> WriteOnlyCell:
    """
    Builds a cell holding the text of the value. Illegal XML characters are removed
    and text starting with `=` is forced to be a string so it's never evaluated as a
    formula by the spreadsheet application.
    """

    text = ILLEGAL_CHARACTERS_RE.sub("", str(value))
    cell = WriteOnlyCell(worksheet, value=text)
    cell.data_type = "s"
    return cell


class ExcelQuerysetSerializer(QuerysetSerializer):
    # Every cell is text, so lists are flattened to the CSV style string.
    can_handle_rich_value = False

    def write_to_file(
        self,
        file_writer: FileWriter,
        excel_include_header=True,
        **kwargs,
    ):
        """
        Writes the rows to a single worksheet using openpyxl's write only mode, so
        rows are streamed to a temporary file instead of being kept in memory.
        """

        workbook = Workbook(write_only=True)
        worksheet = workbook.create_sheet()

        if excel_include_header:
            header = []
            if self.include_row_id:
                header.append("id")
            header.extend(
                field_object["field"].name
                for field_object in self.ordered_field_objects
            )
            worksheet.append([_excel_cell(worksheet, name) for name in header])

        def write_row(row, _):
            worksheet.append(
                [
                    _excel_cell(worksheet, field_serializer(row)[2])
                    for field_serializer in self.field_serializers
                ]
            )

        file_writer.write_rows(self.queryset, write_row)

        with tempfile.TemporaryFile() as temp_file:
            workbook.save(temp_file)
            temp_file.seek(0)
            while chunk := temp_file.read(1024 * 1024):
                file_writer.write_bytes(chunk)


class ExcelTableExporter(_GridTableExporter):
    type = "excel"

    @property
    def file_extension(self) -> str:
        return ".xlsx"

    @property
    def option_serializer_class(self) -> Type[BaseExporterOptionsSerializer]:
        return ExcelExporterOptionsSerializer

    @property
    def queryset_serializer_class(self):
        return ExcelQuerysetSerializer


# ---------------------------------------------------------------------------
# File (zip of the uploaded files)
# ---------------------------------------------------------------------------

# Share of the progress that is used for scanning the rows. The rest is used for
# streaming the zip, which is where the time goes when there are many files.
ROW_SCAN_PROGRESS_WEIGHT = 15


class FileQuerysetSerializer(QuerysetSerializer):
    can_handle_rich_value = True

    def __init__(self, queryset, ordered_field_objects, **kwargs):
        super().__init__(queryset, ordered_field_objects, **kwargs)
        self.file_field_objects = [
            field_object
            for field_object in self.ordered_field_objects
            if field_object["type"].type == "file"
        ]

    def write_to_file(self, file_writer: FileWriter, organize_files=True, **kwargs):
        """
        Streams a zip with the stored files of every file field into the file.

        :param organize_files: Put the files of a row in a `row_<id>/` folder instead
            of all in the root of the zip.
        """

        zip_stream = ExportZipFile(
            compress_level=settings.BASEROW_DEFAULT_ZIP_COMPRESS_LEVEL,
            compress_type=zipstream.ZIP_DEFLATED,
        )
        storage = get_default_storage()
        cache = {}
        total_size = 0

        def write_row(row, _):
            nonlocal total_size
            prefix = f"row_{row.id}/" if organize_files else ""
            for field_object in self.file_field_objects:
                records = getattr(row, field_object["name"]) or []
                if not records:
                    continue
                known_before = len(cache.get("_zip_names", ()))
                prepare_files_for_export(records, cache, zip_stream, storage, prefix)
                # Only count what was really added, files that are shared by rows
                # are added to the zip once.
                if len(cache["_zip_names"]) > known_before:
                    total_size += sum(record.get("size") or 0 for record in records)

        file_writer.write_rows(
            self.queryset, write_row, progress_weight=ROW_SCAN_PROGRESS_WEIGHT
        )

        written = 0
        last_check = time.perf_counter()
        for chunk in zip_stream:
            file_writer.write_bytes(chunk)
            written += len(chunk)
            now = time.perf_counter()
            if total_size and now - last_check > 1:
                last_check = now
                self._update_progress(file_writer, written, total_size)

    @staticmethod
    def _update_progress(file_writer: FileWriter, written: int, total_size: int):
        job = getattr(file_writer, "job", None)
        if job is None:
            return
        job.refresh_from_db()
        if job.is_cancelled_or_expired():
            raise ExportJobCanceledException()
        remaining = 100 - ROW_SCAN_PROGRESS_WEIGHT
        # The compressed chunks can be slightly bigger than the original sizes.
        job.progress_percentage = min(
            ROW_SCAN_PROGRESS_WEIGHT + written / total_size * remaining, 100
        )
        job.save()


class FileTableExporter(_GridTableExporter):
    type = "file"

    @property
    def file_extension(self) -> str:
        return ".zip"

    @property
    def option_serializer_class(self) -> Type[BaseExporterOptionsSerializer]:
        return FileExporterOptionsSerializer

    @property
    def queryset_serializer_class(self):
        return FileQuerysetSerializer
