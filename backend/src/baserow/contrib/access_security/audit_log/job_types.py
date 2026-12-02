import uuid
from typing import Any, Dict

from django.contrib.auth.models import AbstractUser
from django.core.files.base import ContentFile
from django.utils import translation
from django.utils.translation import gettext as _

import unicodecsv as csv
from loguru import logger
from rest_framework import serializers

from baserow.api.exceptions import RequestBodyValidationException
from baserow.contrib.database.api.export.serializers import (
    SUPPORTED_CSV_COLUMN_SEPARATORS,
    SUPPORTED_EXPORT_CHARSETS,
    DisplayChoiceField,
)
from baserow.contrib.database.export.handler import ExportHandler
from baserow.core.action.registries import action_type_registry
from baserow.core.jobs.registries import JobType
from baserow.core.registries import subject_type_registry
from baserow.core.storage import get_default_storage
from baserow.core.user.utils import get_actor_language
from baserow.core.utils import Progress

from ..models import AuditLogExportJob
from .constants import (
    EXPORT_COLUMN_ALIASES,
    EXPORT_COLUMNS,
    EXPORT_JOB_TYPE,
    EXPORT_PAGE_SIZE,
)
from .handler import AuditLogHandler, check_permissions_or_raise
from .rendering import render_description, render_type

UTF8_BOM = b"\xef\xbb\xbf"


def _invalid(field: str, message: str):
    raise RequestBodyValidationException(
        {field: [{"error": message, "code": "invalid"}]}
    )


def normalize_exclude_columns(value: str) -> str:
    """
    :param value: Comma separated column names, legacy names allowed.
    :raises RequestBodyValidationException: For unknown or repeated columns, or when
        nothing would be left to export.
    :return: The canonical names, comma separated.
    """

    names = [n.strip() for n in (value or "").split(",") if n.strip()]
    valid = {name for name, _header in EXPORT_COLUMNS}
    canonical = []
    for name in names:
        name = EXPORT_COLUMN_ALIASES.get(name, name)
        if name not in valid:
            _invalid("exclude_columns", f"{name} is not a valid choice.")
        canonical.append(name)
    if len(set(canonical)) != len(canonical):
        _invalid("exclude_columns", "Duplicate items are not allowed.")
    if len(canonical) >= len(valid):
        _invalid("exclude_columns", "At least one column must be included.")
    return ",".join(canonical)


class _Buffer:
    def __init__(self):
        self.chunks = []

    def write(self, data):
        self.chunks.append(data)

    def take(self) -> bytes:
        data = b"".join(self.chunks)
        self.chunks = []
        return data


class AuditLogExportJobType(JobType):
    """Exports the entries of the audit log to a CSV file."""

    type = EXPORT_JOB_TYPE
    model_class = AuditLogExportJob
    max_count = 1

    request_serializer_field_names = [
        "csv_column_separator",
        "csv_first_row_header",
        "export_charset",
        "filter_actor_id",
        "filter_actor_type",
        "filter_workspace_id",
        "filter_action_type",
        "filter_from_timestamp",
        "filter_to_timestamp",
        "exclude_columns",
        "filter_user_id",
    ]
    request_serializer_field_overrides = {
        "csv_column_separator": DisplayChoiceField(
            choices=SUPPORTED_CSV_COLUMN_SEPARATORS,
            default=",",
            help_text="The value used to separate columns in the CSV file.",
        ),
        "csv_first_row_header": serializers.BooleanField(default=True),
        "export_charset": DisplayChoiceField(
            choices=SUPPORTED_EXPORT_CHARSETS,
            default="utf-8",
            help_text="The character set of the file.",
        ),
        "filter_actor_id": serializers.IntegerField(
            required=False, allow_null=True, min_value=1
        ),
        "filter_actor_type": serializers.CharField(
            required=False, allow_null=True, max_length=255
        ),
        "filter_workspace_id": serializers.IntegerField(
            required=False, allow_null=True, min_value=1
        ),
        "filter_action_type": serializers.CharField(required=False, allow_null=True),
        "filter_from_timestamp": serializers.DateTimeField(
            required=False, allow_null=True
        ),
        "filter_to_timestamp": serializers.DateTimeField(
            required=False, allow_null=True
        ),
        "exclude_columns": serializers.CharField(
            required=False,
            allow_blank=True,
            help_text="Comma separated names of the columns to leave out.",
        ),
        "filter_user_id": serializers.IntegerField(
            required=False,
            allow_null=True,
            help_text="Removed, use filter_actor_id and filter_actor_type.",
        ),
    }

    serializer_field_names = [
        "csv_column_separator",
        "csv_first_row_header",
        "export_charset",
        "filter_actor_id",
        "filter_actor_type",
        "filter_workspace_id",
        "filter_action_type",
        "filter_from_timestamp",
        "filter_to_timestamp",
        "exclude_columns",
        "exported_file_name",
        "created_on",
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
        values = dict(values)
        if values.pop("filter_user_id", None) is not None:
            _invalid(
                "filter_user_id",
                "This filter has been removed. Use filter_actor_id and "
                "filter_actor_type instead.",
            )
        if values.get("filter_actor_id") and not values.get("filter_actor_type"):
            _invalid(
                "filter_actor_type",
                "This field is required when filter_actor_id is provided.",
            )
        if values.get("filter_actor_type") and (
            values["filter_actor_type"] not in subject_type_registry.get_types()
        ):
            _invalid("filter_actor_type", "Unknown actor type.")
        action_type = values.get("filter_action_type")
        if action_type and action_type not in action_type_registry.get_types():
            _invalid("filter_action_type", f"{action_type} is not a valid choice.")

        separators = dict(SUPPORTED_CSV_COLUMN_SEPARATORS)
        charsets = dict(SUPPORTED_EXPORT_CHARSETS)
        separator = values.get("csv_column_separator", ",")
        charset = values.get("export_charset", "utf-8")
        values["csv_column_separator"] = separators.get(separator, separator)
        values["export_charset"] = charsets.get(charset, charset)
        values["exclude_columns"] = normalize_exclude_columns(
            values.get("exclude_columns", "")
        )
        check_permissions_or_raise(user, values.get("filter_workspace_id"))
        return values

    def _get_entries(self, job: AuditLogExportJob):
        return AuditLogHandler.get_entries(
            workspace_id=job.filter_workspace_id,
            action_type=job.filter_action_type,
            from_timestamp=job.filter_from_timestamp,
            to_timestamp=job.filter_to_timestamp,
            actor_type=job.filter_actor_type,
            actor_id=job.filter_actor_id,
        )

    def run(self, job: AuditLogExportJob, progress: Progress) -> None:
        # The permissions could have changed since the job was created.
        check_permissions_or_raise(job.user, job.filter_workspace_id)

        excluded = set(filter(None, job.exclude_columns.split(",")))
        columns = [c for c in EXPORT_COLUMNS if c[0] not in excluded]
        entries = self._get_entries(job)
        total = entries.count()

        file_name = f"{uuid.uuid4()}.csv"
        job.exported_file_name = file_name
        job.save(update_fields=["exported_file_name"])
        path = ExportHandler.export_file_path(file_name)

        buffer = _Buffer()
        writer = csv.writer(
            buffer, delimiter=job.csv_column_separator, encoding=job.export_charset
        )
        parts = []
        if job.export_charset == "utf-8":
            parts.append(UTF8_BOM)

        with translation.override(get_actor_language(job.user)):
            if job.csv_first_row_header:
                writer.writerow([_(header) for _name, header in columns])
                parts.append(buffer.take())
            written = 0
            while True:
                page = list(entries[written : written + EXPORT_PAGE_SIZE])
                if not page:
                    break
                for entry in page:
                    values = self._values(entry)
                    writer.writerow([values[name] for name, _header in columns])
                parts.append(buffer.take())
                written += len(page)
                progress.set_progress(min(99, int(written * 100 / max(total, 1))))

        storage = get_default_storage()
        if storage.exists(path):
            storage.delete(path)
        storage.save(path, ContentFile(b"".join(parts)))

    @staticmethod
    def _values(entry) -> Dict[str, Any]:
        return {
            "workspace_name": entry.workspace_name,
            "workspace_id": entry.workspace_id,
            "type": render_type(entry),
            "description": render_description(entry),
            "timestamp": entry.action_timestamp.isoformat(),
            "ip_address": entry.ip_address,
            "actor_type": entry.actor_type,
            "actor_user_type": entry.actor_user_type,
            "actor_name": entry.actor_name,
            "actor_id": entry.actor_id,
        }

    def before_delete(self, job: AuditLogExportJob):
        if not job.exported_file_name:
            return
        path = ExportHandler.export_file_path(job.exported_file_name)
        try:
            get_default_storage().delete(path)
        except Exception:  # noqa: BLE001
            logger.error(f"The file of audit log export {job.id} can't be deleted.")
