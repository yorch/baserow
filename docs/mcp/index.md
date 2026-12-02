# MCP server

Baserow has a built-in [Model Context Protocol](https://modelcontextprotocol.io) (MCP)
server, always on and with no licence needed. Whatever you can do in the UI should be
possible through MCP: working with rows and tables, building databases, automations,
dashboards and applications, managing a workspace, and administering the instance.
The AI assistant (Kuma) uses the same tools, so both stay in step. See the
[developer guide](../development/mcp-server.md) for the architecture and how to add a
tool.

## Connecting

Clients connect to `<PUBLIC_BACKEND_URL>/mcp`. There are two ways to authenticate:

- **OAuth** (Claude, ChatGPT, Cursor, VS Code and others): the client signs the user in
  and the user picks the tool groups on the consent page. See
  [MCP OAuth sign-in](../installation/mcp-oauth.md) for what a self-hosted installation
  must provide (public HTTPS URL, routing, outbound HTTPS).
- **Endpoint key**: create one under **My settings > MCP server** and send it as
  `Authorization: Bearer <key>`.

**My settings > MCP server** shows copy-ready setup instructions with your own URL.

## Scopes

An endpoint has one of two scopes. Tools of the two scopes are never mixed.

| Scope       | Bound to                     | Who can create it           | Tools                           |
| ----------- | ---------------------------- | --------------------------- | ------------------------------- |
| `workspace` | One user and one workspace   | Any workspace member        | The workspace tool groups below |
| `admin`     | One staff user, no workspace | Instance staff (`is_staff`) | The `admin_*` tool groups below |

Workspace tools respect the roles of the user in that workspace, exactly like the REST
API does, and can only touch data of the endpoint's workspace.

### The admin scope

The admin endpoint acts on the whole instance. Create it with the **Admin MCP**
checkbox in the endpoint form (only visible to staff), or pick the admin option on the
OAuth consent page.

- Only staff users can create or grant one, and only staff users are offered the admin
  tools.
- `is_staff`, `is_active` and the scheduled-for-deletion flag are re-checked from the
  database on **every request and every tool call**, so removing the staff flag
  revokes access immediately, also for OAuth tokens that have not expired.
- Secrets are never returned: AI provider keys are masked, webhook header values are not
  listed and API tokens only show a hint of the key.
- Admin tools are marked "open world", and destructive ones carry the destructive hint,
  so clients ask for confirmation.

## Tool groups

Tools are turned on per group. A connection stores the tool names that were allowed
when it was made: tools added to a group later stay off for existing connections until
the user edits the connection. The "read-only preset" turns on every group marked
below.

### Workspace groups

| Group                         | What it allows                                                        | In the read-only preset | Tools                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| ----------------------------- | --------------------------------------------------------------------- | ----------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `workspace_read`              | Search the workspace                                                  | yes                     | `search_workspace`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                           |
| `workspace_undo`              | Undo and redo changes                                                 | no                      | `undo`, `redo`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                               |
| `trash_read`                  | See the trash                                                         | yes                     | `list_trash`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `trash_edit`                  | Restore from the trash                                                | no                      | `restore_from_trash`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `database_read`               | Read databases                                                        | yes                     | `list_databases`, `list_applications`, `list_tables`, `get_table_schema`, `list_table_rows`, `list_views`, `get_row`, `count_rows`, `aggregate_rows`, `list_row_history`, `list_row_comments`, `search_row_comments`, `get_field_permissions`                                                                                                                                                                                                                                                                                                |
| `database_edit`               | Edit databases                                                        | no                      | `create_rows`, `update_rows`, `create_database`, `update_database`, `create_tables`, `create_fields`, `update_fields`, `create_views`, `create_view_filters`, `set_view_sorts`, `set_field_visibility`, `add_row_colours`, `update_table`, `move_row`, `change_primary_field`, `duplicate_field`, `update_view`, `duplicate_view`, `add_view_filter`, `update_view_filter`, `create_view_filter_group`, `update_view_filter_group`, `set_view_group_bys`, `update_view_field_options`, `create_row_comments`, `update_field_permissions`     |
| `database_delete`             | Delete in databases                                                   | no                      | `delete_rows`, `delete_fields`, `delete_views`, `delete_view_filters`, `delete_row_colours`, `delete_table`, `delete_database`, `delete_view_filter_group`                                                                                                                                                                                                                                                                                                                                                                                   |
| `automation_read`             | Read automations                                                      | no                      | `list_workflows`, `list_nodes`, `list_workflow_history`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                      |
| `automation_edit`             | Edit automations                                                      | no                      | `create_automation`, `update_automation`, `create_workflows`, `publish_workflow`, `pause_workflow`, `add_nodes`, `update_nodes`, `duplicate_workflow`, `test_workflow`                                                                                                                                                                                                                                                                                                                                                                       |
| `automation_delete`           | Delete in automations                                                 | no                      | `delete_nodes`, `delete_automation`, `delete_workflow`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `dashboard_read`              | Read dashboards                                                       | yes                     | `list_dashboards`, `list_widgets`, `get_widget_data`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `agent_channels_read`         | Read agent channels and permissions                                   | yes                     | `list_agent_channels`, `get_agent_participation`, `list_agent_participation_options`                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `agent_channels_edit`         | Manage agent channels and permissions                                 | no                      | `create_agent_channel`, `update_agent_channel`, `update_agent_participation`                                                                                                                                                                                                                                                                                                                                                                                                                                                                 |
| `agent_channels_delete`       | Delete agent channels                                                 | no                      | `delete_agent_channel`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `dashboard_edit`              | Edit dashboards                                                       | no                      | `create_dashboard`, `update_dashboard`, `create_widgets`, `update_widgets`                                                                                                                                                                                                                                                                                                                                                                                                                                                                   |
| `dashboard_delete`            | Delete in dashboards                                                  | no                      | `delete_widgets`, `delete_dashboard`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| `audit_log_read`              | Read the audit log                                                    | no                      | `list_audit_log` (off by default)                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| `builder_read`                | Read application builders                                             | yes                     | `list_builders`, `list_pages`, `list_data_sources`, `list_elements`, `list_element_actions`                                                                                                                                                                                                                                                                                                                                                                                                                                                  |
| `builder_edit`                | Edit application builders                                             | no                      | `create_builder`, `update_builder`, `create_pages`, `update_page`, `create_data_sources`, `update_data_source`, `create_display_elements`, `create_layout_elements`, `create_form_elements`, `create_collection_elements`, `update_element`, `update_element_style`, `move_elements`, `create_element_actions`, `update_element_action`, `setup_page`, `set_theme`                                                                                                                                                                           |
| `builder_delete`              | Delete in application builders                                        | no                      | `delete_element_items`, `delete_builder`, `delete_page`, `delete_data_source`                                                                                                                                                                                                                                                                                                                                                                                                                                                                |
| `data_sources_read`           | Read data source filters                                              | no                      | `list_filterable_data_sources`, `list_service_filters`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| `data_sources_edit`           | Edit data source filters                                              | no                      | `update_service_filters`                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                                     |
| `workspace_management_read`   | Read workspace settings, members and invitations                      | yes                     | `list_workspaces`, `list_workspace_members`, `list_workspace_invitations`, `list_snapshots`, `list_webhooks`, `list_api_tokens`, `list_integrations`, `list_notifications`, `get_job`, `list_teams`, `get_team`, `list_team_members`, `list_roles`, `list_role_assignments`, `list_effective_access`                                                                                                                                                                                                                                         |
| `workspace_management_edit`   | Manage the workspace, its members, webhooks and API tokens            | no                      | `create_workspace`, `update_workspace`, `update_workspace_member`, `create_workspace_invitation`, `update_workspace_invitation`, `duplicate_workspace_application`, `export_workspace_applications`, `create_snapshot`, `restore_snapshot`, `create_webhook`, `update_webhook`, `create_api_token`, `update_api_token`, `create_integration`, `update_integration`, `mark_notifications_read`, `create_team`, `update_team`, `add_team_member`, `invite_to_team`, `create_team_invitation_link`, `assign_role`, `invite_with_role_on_object` |
| `workspace_management_delete` | Delete or leave workspaces, remove members and delete workspace items | no                      | `delete_workspace`, `leave_workspace`, `remove_workspace_member`, `delete_workspace_invitation`, `delete_workspace_application`, `delete_snapshot`, `delete_webhook`, `delete_api_token`, `delete_integration`, `delete_team`, `remove_team_member`, `delete_team_invitation_link`                                                                                                                                                                                                                                                           |

Tools marked "off by default" have to be switched on explicitly, even when their group
is enabled.

### Admin groups (staff-scoped endpoint)

| Group          | What it allows                                                | In the read-only preset | Tools                                                                                                                                                                                                                                                                          |
| -------------- | ------------------------------------------------------------- | ----------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `admin_read`   | Read the instance: users, workspaces, settings and statistics | yes                     | `admin_list_users`, `admin_get_user`, `admin_get_dashboard_stats`, `admin_list_workspaces`, `admin_get_instance_settings`, `admin_list_ai_providers`, `admin_list_user_templates`, `admin_get_user_template_counts`, `admin_list_audit_log`, `admin_get_audit_log_export`      |
| `admin_edit`   | Administer the instance: edit users, settings and templates   | no                      | `admin_update_user`, `admin_disable_user_two_factor_auth`, `admin_update_instance_settings`, `admin_set_ai_provider_active`, `admin_approve_user_template`, `admin_reject_user_template`, `admin_block_user_template`, `admin_unblock_user_template`, `admin_export_audit_log` |
| `admin_delete` | Delete users and workspaces on the instance                   | no                      | `admin_delete_user`, `admin_delete_workspace`                                                                                                                                                                                                                                  |

## Limits

- **Rate limit**: `POST /mcp` is limited per endpoint with a fixed window counter in
  Redis. `BASEROW_MCP_RATE_LIMITS` sets it (default `300/m,6000/h`). Over the limit the
  server answers `429` with a `Retry-After` header. The legacy SSE transport is not
  limited.
- **Response size**: tool results are cut to `BASEROW_MCP_MAX_RESPONSE_CHARS` characters
  so a large table cannot flood the client's context.
- The OAuth endpoints have their own limits and CIMD options, see the MCP rows of the
  [configuration](../installation/configuration.md).

## Undo

Writes made through MCP are action types, so they are audit-logged, and the `undo` and
`redo` tools (group `workspace_undo`) revert the latest change made through the same
endpoint, everything one tool call changed at once.

## Not available over MCP

- Impersonating a user, managing authentication providers, and importing an application
  from an uploaded file.
- File uploads.
