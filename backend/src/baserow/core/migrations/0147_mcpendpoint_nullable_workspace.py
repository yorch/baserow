import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    """
    Allows staff-scoped MCP endpoints, which have no workspace. Making the column
    nullable is compatible with the previous version, which never creates such rows.
    """

    dependencies = [
        ("core", "0146_sharedapplication"),
    ]

    operations = [
        migrations.AlterField(
            model_name="mcpendpoint",
            name="workspace",
            field=models.ForeignKey(
                blank=True,
                help_text="The workspace that the MCP endpoint belongs to. Null for a staff-scoped (instance admin) endpoint, which can only be owned by staff.",
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                to="core.workspace",
            ),
        ),
        migrations.AddConstraint(
            model_name="mcpendpoint",
            constraint=models.UniqueConstraint(
                condition=models.Q(
                    ("oauth_client_id__isnull", False), ("workspace__isnull", True)
                ),
                fields=("user", "oauth_client_id"),
                name="mcp_endpoint_unique_admin_oauth_grant",
            ),
        ),
    ]
