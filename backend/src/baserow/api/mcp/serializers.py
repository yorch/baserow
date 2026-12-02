from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from baserow.core.mcp.constants import SCOPE_ADMIN, SCOPE_WORKSPACE
from baserow.core.mcp.models import MCPEndpoint
from baserow.core.mcp.registries import mcp_tool_registry


class AllowedToolsField(serializers.ListField):
    """
    A non-empty list of unique tool names. Whether the endpoint can use them is
    checked by the handler.
    """

    def __init__(self, **kwargs):
        super().__init__(child=serializers.CharField(), allow_empty=False, **kwargs)

    def to_internal_value(self, data):
        names = super().to_internal_value(data)
        if len(set(names)) != len(names):
            raise serializers.ValidationError("Tools must be unique.")
        return names


class MCPEndpointSerializer(serializers.ModelSerializer):
    """
    Serializes a complete MCP endpoint object.
    """

    workspace_id = serializers.IntegerField(
        read_only=True,
        allow_null=True,
        help_text="Null for a staff-scoped endpoint.",
    )
    workspace_name = serializers.SerializerMethodField(
        help_text="Null for a staff-scoped endpoint."
    )
    scope = serializers.ChoiceField(
        choices=[SCOPE_WORKSPACE, SCOPE_ADMIN],
        read_only=True,
        help_text="`workspace` for an endpoint of one workspace, `admin` for a "
        "staff-scoped endpoint that exposes the instance administration tools.",
    )
    allowed_tools = serializers.SerializerMethodField()

    class Meta:
        model = MCPEndpoint
        fields = (
            "id",
            "name",
            "key",
            "workspace_id",
            "workspace_name",
            "scope",
            "allowed_tools",
            "created",
        )
        read_only_fields = ("id", "key", "created")

    @extend_schema_field(serializers.CharField(allow_null=True))
    def get_workspace_name(self, endpoint):
        return endpoint.workspace.name if endpoint.workspace_id else None

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_allowed_tools(self, endpoint):
        return mcp_tool_registry.get_allowed_names(endpoint)


class CreateMCPEndpointSerializer(serializers.ModelSerializer):
    """
    Used for validating the creation of a new MCP endpoint.
    """

    workspace_id = serializers.IntegerField(required=False)
    scope = serializers.ChoiceField(
        choices=[SCOPE_WORKSPACE, SCOPE_ADMIN],
        default=SCOPE_WORKSPACE,
        help_text="Use `admin` to create a staff-scoped endpoint without a "
        "workspace. Only staff users can.",
    )

    class Meta:
        model = MCPEndpoint
        fields = ("name", "workspace_id", "scope")

    def to_internal_value(self, data):
        # Only a staff-scoped endpoint has no workspace.
        is_admin = isinstance(data, dict) and data.get("scope") == SCOPE_ADMIN
        self.fields["workspace_id"].required = not is_admin
        return super().to_internal_value(data)

    def validate(self, data):
        if data["scope"] == SCOPE_ADMIN and data.get("workspace_id") is not None:
            raise serializers.ValidationError(
                {"workspace_id": "A staff-scoped endpoint has no workspace."}
            )
        return data


class UpdateMCPEndpointSerializer(serializers.ModelSerializer):
    """
    Used for validating updating an existing MCP endpoint.
    """

    allowed_tools = AllowedToolsField(required=False)

    class Meta:
        model = MCPEndpoint
        fields = ("name", "allowed_tools")
        extra_kwargs = {"name": {"required": False}}

    def validate(self, data):
        if not data:
            raise serializers.ValidationError(
                "Provide the name or allowed_tools to change."
            )
        return data


class UpdateAllowedToolsSerializer(serializers.Serializer):
    allowed_tools = AllowedToolsField()
