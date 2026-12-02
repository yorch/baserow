import uuid
from typing import Any, Dict

from django.contrib.auth.models import AbstractUser
from django.core.files.base import ContentFile

import unicodecsv as csv
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied

from baserow.contrib.database.api.export.serializers import (
    SUPPORTED_CSV_COLUMN_SEPARATORS,
    SUPPORTED_EXPORT_CHARSETS,
    DisplayChoiceField,
)
from baserow.contrib.database.export.handler import ExportHandler
from baserow.core.jobs.registries import JobType
from baserow.core.storage import get_default_storage
from baserow.core.utils import Progress

from ..models import DataScanResult, DataScanResultExportJob
from .constants import EXPORT_CSV_HEADERS, EXPORT_JOB_TYPE, EXPORT_PAGE_SIZE

UTF8_BOM = b"\xef\xbb\xbf"


def get_export_file_path(file_name: str) -> str:
    return ExportHandler.export_file_path(file_name)


class DataScanResultExportJobType(JobType):
    """
    Exports the results of the data scans to a CSV file. It's reserved for staff.
    """

    type = EXPORT_JOB_TYPE
    model_class = DataScanResultExportJob
    max_count = 1

    request_serializer_field_names = [
        "csv_column_separator",
        "csv_first_row_header",
        "export_charset",
        "filter_scan_id",
    ]
    request_serializer_field_overrides = {
        "csv_column_separator": DisplayChoiceField(
            choices=SUPPORTED_CSV_COLUMN_SEPARATORS,
            default=",",
            help_text="The value used to separate columns in the CSV file.",
        ),
        "csv_first_row_header": serializers.BooleanField(
            default=True,
            help_text="Whether the first row of the file is a header.",
        ),
        "export_charset": DisplayChoiceField(
            choices=SUPPORTED_EXPORT_CHARSETS,
            default="utf-8",
            help_text="The character set of the file.",
        ),
        "filter_scan_id": serializers.IntegerField(
            required=False,
            allow_null=True,
            min_value=1,
            help_text="Only export the results of this scan.",
        ),
    }

    serializer_field_names = [
        "csv_column_separator",
        "csv_first_row_header",
        "export_charset",
        "filter_scan_id",
        "exported_file_name",
        "url",
    ]
    serializer_field_overrides = {
        "csv_column_separator": DisplayChoiceField(
            choices=SUPPORTED_CSV_COLUMN_SEPARATORS, read_only=True
        ),
        "export_charset": DisplayChoiceField(
            choices=SUPPORTED_EXPORT_CHARSETS, read_only=True
        ),
        "url": serializers.ReadOnlyField(),
    }

    def prepare_values(
        self, values: Dict[str, Any], user: AbstractUser
    ) -> Dict[str, Any]:
        if not user.is_staff:
            raise PermissionDenied()

        values = dict(values)
        separators = dict(SUPPORTED_CSV_COLUMN_SEPARATORS)
        charsets = dict(SUPPORTED_EXPORT_CHARSETS)
        separator = values.get("csv_column_separator", ",")
        charset = values.get("export_charset", "utf-8")
        values["csv_column_separator"] = separators.get(separator, separator)
        values["export_charset"] = charsets.get(charset, charset)
        return values

    def run(self, job: DataScanResultExportJob, progress: Progress) -> None:
        results = DataScanResult.objects.select_related(
            "scan", "table__database__workspace", "field"
        ).order_by("-first_identified_on", "-id")
        if job.filter_scan_id:
            results = results.filter(scan_id=job.filter_scan_id)

        file_name = f"data_scan_results_{uuid.uuid4().hex[:8]}.csv"
        # Stored before writing, so a failed export can still clean its file up.
        job.exported_file_name = file_name
        job.save(update_fields=["exported_file_name"])

        total = results.count()
        storage = get_default_storage()
        path = get_export_file_path(file_name)
        written = 0

        class Buffer:
            def __init__(self):
                self.chunks = []

            def write(self, data):
                self.chunks.append(data)

            def take(self) -> bytes:
                data = b"".join(self.chunks)
                self.chunks = []
                return data

        buffer = Buffer()
        # The csv module is given the encoding, the BOM is added by hand.
        writer = csv.writer(
            buffer, delimiter=job.csv_column_separator, encoding=job.export_charset
        )
        parts = []
        if job.export_charset == "utf-8":
            parts.append(UTF8_BOM)
        if job.csv_first_row_header:
            writer.writerow(EXPORT_CSV_HEADERS)
            parts.append(buffer.take())

        offset = 0
        while True:
            page = list(results[offset : offset + EXPORT_PAGE_SIZE])
            if not page:
                break
            for result in page:
                writer.writerow(self._row(result))
            parts.append(buffer.take())
            offset += EXPORT_PAGE_SIZE
            written += len(page)
            progress.set_progress(min(99, int(written * 100 / max(total, 1))))

        content = b"".join(parts)
        if storage.exists(path):
            storage.delete(path)
        storage.save(path, ContentFile(content))

    @staticmethod
    def _row(result: DataScanResult):
        table = result.table
        database = table.database
        return [
            result.scan.name,
            database.workspace.name,
            database.name,
            table.name,
            result.field.name,
            result.row_id,
            result.matched_value,
            result.first_identified_on.isoformat(),
            result.last_identified_on.isoformat(),
        ]

    def before_delete(self, job: DataScanResultExportJob):
        if job.exported_file_name:
            get_default_storage().delete(get_export_file_path(job.exported_file_name))
