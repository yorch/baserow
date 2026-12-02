from rest_framework import serializers

from baserow.contrib.database.api.export.serializers import (
    BaseExporterOptionsSerializer,
)


class JsonExporterOptionsSerializer(BaseExporterOptionsSerializer):
    """The JSON exporter has no options besides the common ones."""


class XmlExporterOptionsSerializer(BaseExporterOptionsSerializer):
    """The XML exporter has no options besides the common ones."""


class ExcelExporterOptionsSerializer(BaseExporterOptionsSerializer):
    excel_include_header = serializers.BooleanField(
        default=True,
        help_text="Whether or not to generate the field names as header row at the "
        "top of the Excel file.",
    )


class FileExporterOptionsSerializer(BaseExporterOptionsSerializer):
    organize_files = serializers.BooleanField(
        default=True,
        help_text="Whether or not to group files by row id in the export.",
    )
