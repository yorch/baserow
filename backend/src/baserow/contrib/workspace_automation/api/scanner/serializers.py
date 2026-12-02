from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from baserow.contrib.workspace_automation.models import DataScan, DataScanResult
from baserow.contrib.workspace_automation.scanner.constants import (
    FREQUENCIES,
    FREQUENCY_MANUAL,
    PATTERN_MAX_LENGTH,
    SCAN_TYPES,
)


class DataScanSerializer(serializers.ModelSerializer):
    workspace_ids = serializers.SerializerMethodField()
    list_items = serializers.SerializerMethodField()
    results_count = serializers.SerializerMethodField()
    source_workspace_id = serializers.SerializerMethodField()
    source_database_id = serializers.SerializerMethodField()

    class Meta:
        model = DataScan
        fields = (
            "id",
            "name",
            "scan_type",
            "pattern",
            "frequency",
            "scan_all_workspaces",
            "workspace_ids",
            "is_running",
            "last_run_started_at",
            "last_run_finished_at",
            "last_error",
            "list_items",
            "results_count",
            "source_table_id",
            "source_field_id",
            "whole_words",
            "source_workspace_id",
            "source_database_id",
            "created_on",
            "updated_on",
        )
        read_only_fields = fields

    @extend_schema_field(serializers.ListField(child=serializers.IntegerField()))
    def get_workspace_ids(self, scan):
        return [workspace.id for workspace in scan.workspaces.all()]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_list_items(self, scan):
        return [item.value for item in scan.list_items.all()]

    @extend_schema_field(OpenApiTypes.INT)
    def get_results_count(self, scan):
        count = getattr(scan, "results_count", None)
        return count if count is not None else scan.results.count()

    @extend_schema_field(OpenApiTypes.INT)
    def get_source_workspace_id(self, scan):
        table = scan.source_table
        return table.database.workspace_id if table else None

    @extend_schema_field(OpenApiTypes.INT)
    def get_source_database_id(self, scan):
        table = scan.source_table
        return table.database_id if table else None


class DataScanWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=255)
    scan_type = serializers.ChoiceField(choices=SCAN_TYPES)
    pattern = serializers.CharField(
        max_length=PATTERN_MAX_LENGTH,
        required=False,
        allow_null=True,
        allow_blank=True,
        help_text="A = a letter, D = a digit, X = any character. Use a backslash to "
        "match one of these characters or a punctuation mark literally.",
    )
    frequency = serializers.ChoiceField(choices=FREQUENCIES, default=FREQUENCY_MANUAL)
    scan_all_workspaces = serializers.BooleanField(default=True)
    workspace_ids = serializers.ListField(
        child=serializers.IntegerField(), required=False, default=list
    )
    list_items = serializers.ListField(
        child=serializers.CharField(allow_blank=True, max_length=10000),
        required=False,
        default=list,
    )
    source_table_id = serializers.IntegerField(required=False, allow_null=True)
    source_field_id = serializers.IntegerField(required=False, allow_null=True)
    whole_words = serializers.BooleanField(default=True)


class DataScanUpdateSerializer(DataScanWriteSerializer):
    name = serializers.CharField(max_length=255, required=False)
    scan_type = serializers.ChoiceField(choices=SCAN_TYPES, required=False)


class DataScanResultSerializer(serializers.ModelSerializer):
    scan_name = serializers.SerializerMethodField()
    workspace_name = serializers.SerializerMethodField()
    database_id = serializers.SerializerMethodField()
    database_name = serializers.SerializerMethodField()
    table_name = serializers.SerializerMethodField()
    field_name = serializers.SerializerMethodField()

    class Meta:
        model = DataScanResult
        fields = (
            "id",
            "scan_id",
            "scan_name",
            "workspace_name",
            "database_id",
            "database_name",
            "table_id",
            "table_name",
            "field_name",
            "row_id",
            "matched_value",
            "first_identified_on",
            "last_identified_on",
        )
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.STR)
    def get_scan_name(self, result):
        return result.scan.name if result.scan else None

    @extend_schema_field(OpenApiTypes.STR)
    def get_workspace_name(self, result):
        return result.table.database.workspace.name if result.table else None

    @extend_schema_field(OpenApiTypes.INT)
    def get_database_id(self, result):
        return result.table.database_id if result.table else None

    @extend_schema_field(OpenApiTypes.STR)
    def get_database_name(self, result):
        return result.table.database.name if result.table else None

    @extend_schema_field(OpenApiTypes.STR)
    def get_table_name(self, result):
        return result.table.name if result.table else None

    @extend_schema_field(OpenApiTypes.STR)
    def get_field_name(self, result):
        return result.field.name if result.field else None


class WorkspaceStructureFieldSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    type = serializers.CharField()


class WorkspaceStructureTableSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    fields = WorkspaceStructureFieldSerializer(many=True)


class WorkspaceStructureDatabaseSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    tables = WorkspaceStructureTableSerializer(many=True)
