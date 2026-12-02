from django.contrib.auth import get_user_model
from django.db import models

from baserow.core.managers import CTEManager
from baserow.core.mixins import (
    HierarchicalModelMixin,
    ParentWorkspaceTrashableModelMixin,
)
from baserow.core.models import Workspace

User = get_user_model()


class MCPEndpointManager(CTEManager):
    """
    Leaves out the endpoints of trashed workspaces, like the manager of
    ``ParentWorkspaceTrashableModelMixin``, but keeps the staff-scoped endpoints:
    they have no workspace, so a filter on the workspace's trashed flag alone would
    hide them.
    """

    def get_queryset(self):
        return (
            super()
            .get_queryset()
            .filter(
                models.Q(workspace__isnull=True) | models.Q(workspace__trashed=False)
            )
        )


class MCPEndpoint(
    HierarchicalModelMixin,
    ParentWorkspaceTrashableModelMixin,
    models.Model,
):
    """
    An MCP endpoint can be used to authenticate and access the Baserow MCP server.
    It provides API access to the Machine Comprehension Protocol.
    """

    objects = MCPEndpointManager()

    name = models.CharField(
        max_length=100,
        help_text="The human readable name of the MCP endpoint for the user.",
    )
    key = models.CharField(
        max_length=32,
        unique=True,
        db_index=True,
        null=True,
        blank=True,
        help_text="The unique endpoint key that can be used to authorize for the MCP "
        "service. Null for OAuth grants, which only accept their access tokens.",
    )
    created = models.DateTimeField(auto_now_add=True)
    user = models.ForeignKey(
        User, on_delete=models.CASCADE, help_text="The user that owns the MCP endpoint."
    )
    workspace = models.ForeignKey(
        Workspace,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text="The workspace that the MCP endpoint belongs to. Null for a "
        "staff-scoped (instance admin) endpoint, which can only be owned by staff.",
    )
    allowed_tools = models.JSONField(
        null=True,
        blank=True,
        default=None,
        help_text="Names of the MCP tools this endpoint may use. Null is only left "
        "by older versions and allows the legacy default tools.",
    )
    oauth_client_id = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        db_index=True,
        help_text="The OAuth client this endpoint was created for by consent. Null "
        "for endpoints created by the user.",
    )

    class Meta:
        ordering = ("id",)
        constraints = [
            models.UniqueConstraint(
                fields=["user", "workspace", "oauth_client_id"],
                condition=models.Q(oauth_client_id__isnull=False),
                name="mcp_endpoint_unique_oauth_grant",
            ),
            # NULL workspaces never collide in the constraint above, so a staff
            # user's grant of a client needs its own.
            models.UniqueConstraint(
                fields=["user", "oauth_client_id"],
                condition=models.Q(
                    oauth_client_id__isnull=False, workspace__isnull=True
                ),
                name="mcp_endpoint_unique_admin_oauth_grant",
            ),
        ]

    def get_parent(self):
        return self.workspace

    @property
    def scope(self) -> str:
        """
        ``admin`` for a staff-scoped endpoint, which has no workspace and exposes
        the instance administration tools, otherwise ``workspace``.
        """

        from baserow.core.mcp.constants import SCOPE_ADMIN, SCOPE_WORKSPACE

        return SCOPE_ADMIN if self.workspace_id is None else SCOPE_WORKSPACE

    @property
    def is_admin(self) -> bool:
        return self.workspace_id is None

    @property
    def undo_session_id(self) -> str:
        """
        The undo session of the changes made through this endpoint. It's the same
        for every request, because Streamable HTTP is stateless and has no
        connection to tie a session to.
        """

        return f"mcp-{self.id}"
