# Feature spec: Enterprise RBAC (roles) and Teams

Source area: `enterprise/backend/src/baserow_enterprise/{role,teams,scopes.py,structure_types.py,trash_types.py,signals.py,tasks.py,api/role,api/teams,api/member_data_types.py,api/invitation_data_types.py}`, `enterprise/web-frontend/modules/baserow_enterprise/*`, `enterprise/docs/RBAC-guide.md`.
In the rebuild ALL licence/feature gating (the original gates on feature ids "rbac" and "teams" through `LicenseHandler.workspace_has_feature` / `raise_if_user_doesnt_have_feature`, frontend `$hasFeature(EnterpriseFeatures.RBAC|TEAMS)`) is removed: RBAC and teams are always on for every workspace. Wherever this spec says "(gated originally)" there is nothing to gate.

## 1. Summary and user stories

* A workspace admin gives each workspace member (and each identity, and each team) one of the roles ADMIN, BUILDER, EDITOR, COMMENTER, VIEWER, NO_ACCESS or NO_ROLE_LOW_PRIORITY ("No role") at the workspace level, and can override it for one application (database/application builder/dashboard/automation/agent...), one table or one restricted view ("scope").
* A role is a named set of core operation names. Permission checks (`CoreHandler().check_permissions`) are answered by a new permission manager type `role` that computes which roles apply to the actor for the context object and allows the operation if any applying role contains it.
* Admins create teams in a workspace, put members/identities in them and give the team a default (workspace-level) role and, optionally, roles on applications/tables/views. Team roles combine with personal roles (rules below).
* Admins (and admins of an application/table/view) can share an object: add existing members/teams/identities with a role, invite new people by email with a role on that object only ("scoped invitation"), or create a permanent invite link that gives a role on that object ("scoped invitation link"). People can also be invited to a team by email or via a team link.
* Members see their own effective permissions on the frontend through the permission object produced by the `role` manager; roles/permissions updates are pushed live ("permissions_updated" websocket event).
* Teams and role assignments are exported/duplicated with applications when `include_permission_data` is requested.

## 2. Backend

### 2.1 Core extension points that exist (MIT core) and that this feature uses

All of these ALREADY exist in `backend/src/baserow/` (read them there):

| Hook | Location | Role in this feature |
|---|---|---|
| `PermissionManagerType` (+ `permission_manager_type_registry`) with `check_multiple_permissions`, `get_permissions_object`, `filter_queryset`, `filter_queryset_for_workspaces`, `get_workspace_user_role_uid`, `get_workspace_role_uid`, `get_roles`, `is_workspace_role_uid_valid`, `is_workspace_role_upgrade`, `actor_is_supported`, `supported_actor_types` | `core/registries.py` | Subclass `RolePermissionManagerType` (type `"role"`). The role manager overrides: `check_multiple_permissions`, `get_permissions_object`, `filter_queryset`, `filter_queryset_for_workspaces`, `get_workspace_role_uid`, `is_workspace_role_uid_valid`, `is_workspace_role_upgrade`. (It does NOT override `get_workspace_user_role_uid` except through its default which delegates to `get_workspace_role_uid(workspace_user.permissions, workspace_user.workspace)`; `get_roles` is not overridden.) |
| `settings.PERMISSION_MANAGERS` ordering + `CoreHandler.check_multiple_permissions/get_permissions/filter_queryset/filter_queryset_for_workspaces/get_workspace_role_uid/raise_if_invalid_workspace_role/get_workspace_user_role_uid/is_workspace_role_upgrade/get_stored_workspace_role_uid` | `core/handler.py`, `config/settings/base.py` (list already contains `"role"`; it is removed when `baserow_enterprise` not in `INSTALLED_APPS`) | See 2.2 |
| `OperationType`, `operation_type_registry`, `WorkspaceCoreOperationType`, `ApplicationOperationType`, `DatabaseTableOperationType`, `ViewOperationType` (context scope classes) | `core/registries.py`, `core/operations.py`, `contrib/database/{table,views}/operations.py` | Base classes of the 8 role operations and of the team operations |
| `ObjectScopeType` / `object_scope_type_registry` (hierarchy, `level`, `get_parent_scope`, `get_filter_for_scope_type`, `get_enhanced_queryset`, `are_objects_child_of`, `scope_includes_context`, `scope_type_includes_scope_type`, `get_objects_in_scopes`) | `core/registries.py`, `core/object_scopes.py` | Register `team` and `team_subject` scope types; the role manager walks the scope hierarchy |
| `SubjectType` / `subject_type_registry` (`has_direct_workspace_roles`, `get_workspace_subjects`, `get_workspace_role_uids`, `set_workspace_role_uid`, `is_workspace_role_fallback`, `are_in_workspace`, `get_users_included_in_subject`, `options_list_operation_type`, `get_trashed_subjects_queryset`, `get_serializer`, `get_options_queryset`, `get_queryset`) | `core/registries.py`, `core/subjects.py` | `auth.User` (people + identities) already exists: it stores the workspace-level role in `WorkspaceUser.permissions` (`has_direct_workspace_roles = True`), `is_workspace_role_fallback(uid)` is true only for NO_ROLE_LOW_PRIORITY. Enterprise adds subject type `baserow_enterprise.Team` |
| `InvitationLinkScopeType` / `invitation_link_scope_type_registry` + `WorkspaceInvitationLink.scope` (generic FK `scope_type`, `scope_id`) | `core/registries.py`, `core/models.py` | Enterprise registers one `RoleInvitationLinkScopeType` per role-assignable scope type except `workspace`, plus `TeamInvitationLinkScopeType` (type `team`) |
| `WorkspaceInvitation` (`permissions` field), signal `workspace_invitation_accepted`, `workspace_user_updated`, `permissions_updated`, `CoreHandler.create_workspace_invitation`, `get_workspace_invitation_link`, `invitation_link_signups_allowed` | `core/models.py`, `core/signals.py`, `core/handler.py` | Scoped / team invitations attach to the core invitation and are applied on `workspace_invitation_accepted` (fires before the invitation row is deleted) |
| `MemberDataType` (`member_data_registry`) and `InvitationDataType` (`invitation_data_registry`) | `api/user/registries.py`, `api/workspaces/invitations/registries.py` | Enterprise registers member data types `teams`, `role`, `role_assignment_count`, `team_workspace_role` and invitation data types `scopes`, `teams` (see 2.5) |
| `SerializationProcessorType` / `serialization_processor_registry`, `ImportExportConfig.include_permission_data` | `core/registries.py` | `role_assignment_serialization_processors` (2.7) |
| `TrashableItemType`, `TrashHandler`, `make_trashable_mixin`, `HierarchicalModelMixin`, `TrashableModelMixin`, `CreatedAndUpdatedOnMixin` | `core/trash/registries.py`, `core/mixins.py` | Team (trashable) and TeamSubject (child-trashable via parent team) |
| `ActionType`, `ActionScopeType` (`action_scope_registry`, `WorkspaceActionScopeType`) | `core/action/` | Team and role action types (none undoable) |
| `Operation` model (`baserow.core.models.Operation`, unique `name`) | `core/models.py` | `Role.operations` M2M |
| `Workspace`, `Application`, `View`, `Table` hierarchy; `Workspace.has_openable_template` irrelevant | | |
| `broadcast_to_users` Celery task (`baserow.ws.tasks`) | | websocket push |
| `workspace_role_availability` manager (core) denies actors whose stored role is unavailable | `core/permission_manager.py` | runs first; no enterprise change |
| `local_cache` (`core/cache.py`) | | per-request role caching |

There is no core hook that is missing for this feature (see section 7 for the few details that must be present: `settings.BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED`, `READ_ROLE...` constants).

### 2.2 Position in PERMISSION_MANAGERS and composition

Current order (core settings): `workspace_role_availability, view_ownership(premium), core, setting_operation, staff, allow_if_template, allow_builder_preview, element_visibility, allow_public_builder, member, token, agent_participation, write_field_values(enterprise), role(enterprise), basic, automation_workflow, automation_node`.

`CoreHandler.check_multiple_permissions` walks the list in order; for each manager it passes only the still-undetermined checks whose actor `actor_is_supported`; the first manager returning a non-None entry for a check decides it (True, or a PermissionException = denied). Checks nobody decides are DENIED. Consequences for `role`:
* `role` sits after `member` (rejects non-members with `UserNotInWorkspace`), `token`, `agent_participation`, `write_field_values`, so those can deny/allow first; and before `basic`, `automation_workflow`, `automation_node`.
* `role` decides EVERY check it receives for a workspace (returns True or `PermissionDenied`), so `basic` (admin-only list) is never reached for such checks: the role's operation sets are the whole truth. With "always enabled" semantics, `basic` becomes dead code for workspace-scoped checks but must remain registered (it handles workspace-less checks and the case where enterprise is absent).
* `role` returns `{}` (no opinion) when `workspace is None`. (Originally also when RBAC not licensed for the workspace: not applicable in the rebuild; `is_enabled(workspace)` always true.)
* `supported_actor_types = ["auth.User"]` (humans and identities); tokens/anonymous are handled by other managers.
* `get_permissions_object(actor, workspace)` is concatenated into the `/workspaces/{id}/permissions/` response (`[{name: "role", permissions: {...}}]`). Format (per operation type in `operation_type_registry.get_all()`): `{ "<operation.type>": {"default": bool, "exceptions": [context object ids]} }`. Frontend `hasPermission` rule: allowed iff (`default` and context id not in `exceptions`) or (not `default` and context id in `exceptions`). The workspace admin case returns `exceptions: []` and default = op in admin role. Returns `None` when workspace is None.
* Other managers to consider: `view_ownership` (premium, before `core`) and `write_field_values` (enterprise field-level permissions, before `role`) are separate features (see section 7).
* `filter_queryset` / `filter_queryset_for_workspaces`: `role` filters list querysets per operation: if the op is allowed by default for the workspace then `exclude(id__in=exception_ids)`; if not allowed by default then `filter(id__in=exception_ids)` or `.none()` when no exceptions. In the multi-workspace variant it returns `WorkspaceFilterDecision(q=~Q(id__in=...))`, `WorkspaceFilterDecision(q=Q(id__in=...))`, or `WorkspaceFilterDecision(deny=True)` per workspace id (nothing for workspaces where the op is allowed with no exceptions).
* Manager methods used by core handlers: `get_workspace_role_uid(role_uid, workspace)` returns the uid of `get_role_by_uid(role_uid, use_fallback=True)` (so unknown uid -> `NO_ACCESS`, alias `MEMBER` -> `BUILDER`). `is_workspace_role_uid_valid` returns True iff the role exists (alias-resolved), is not hidden and is global (workspace is NULL) or belongs to that workspace; unknown -> False. `is_workspace_role_upgrade(current, new)` is True iff operation-set(new) is a STRICT superset of operation-set(current) (set `>`), where current resolves with fallback and an unknown `new` -> False.
* Role (ADMIN/MEMBER) stored values: the core `WorkspaceUser.permissions` stores `ADMIN`, `MEMBER` (builder is stored as `MEMBER`; `CoreHandler.get_stored_workspace_role_uid("BUILDER") == "MEMBER"`) or any role uid (EDITOR, COMMENTER, VIEWER, NO_ACCESS, NO_ROLE_LOW_PRIORITY).

### 2.3 Domain model (app label `baserow_enterprise`)

All new tables; no changes to core tables (core already has `WorkspaceUser.permissions`, `WorkspaceInvitation.permissions`, `WorkspaceInvitationLink` with generic scope). New tables so ZDM-safe by construction.

**Role** (`CreatedAndUpdatedOnMixin`): `uid` CharField(255) UNIQUE, indexed, default `uuid4`; `name` CharField(255) (default roles use `role.<UID>`, e.g. `role.ADMIN`, translated client side); `operations` M2M -> core `Operation` (related_name `roles`); `default` Bool (true for built-in); `hidden` Bool (db_default False; hidden roles are never listable/assignable through the API: `RoleField` queryset filters `hidden=False`); `workspace` FK Workspace null (CASCADE, related `roles`) for custom workspace roles (unused by built-ins; roles with a workspace are valid only in that workspace). Natural key = `(uid,)`. Ordering by id. Role cache: handler keeps process-wide caches by uid and id (prefetching operations); must be invalidated when roles are re-synced.

**RoleAssignment** (`CreatedAndUpdatedOnMixin`): generic subject (`subject_type` FK ContentType related `role_subject_assignments`, `subject_id` int), `role` FK Role (CASCADE), `workspace` FK Workspace (CASCADE, related `role_assignments`), generic scope (`scope_type` FK ContentType related `role_scope_assignments`, `scope_id` int). UNIQUE (`scope_id`,`scope_type`,`subject_id`,`subject_type`) named `subject_and_scope_uniqueness`. No DB cascade for the generic FKs: post_delete receivers delete assignments when a subject (every registered subject model) or a scope (every role-assignable scope model: Application, Table, View, plus `Field`) or a `WorkspaceUser` is deleted; scope deletion also deletes `WorkspaceScopedInvitation` and `WorkspaceInvitationLink` rows pointing at that scope. A user's role assignments in a workspace are removed when they leave it (WorkspaceUser post_delete, only for that workspace).
* IMPORTANT storage rule: for subject types with `has_direct_workspace_roles` (users/identities) a role on the workspace scope is NOT stored as a RoleAssignment but in `WorkspaceUser.permissions` (via `subject_type.set_workspace_role_uid`; builder stored as MEMBER). Any legacy RoleAssignment rows for (user, workspace-scope) are ignored on reads and deleted when the direct role is set. Teams are different: a team's workspace role IS a RoleAssignment (subject team, scope workspace) and is what `Team.default_role` reflects.

**Team** (`HierarchicalModelMixin`, `TrashableModelMixin`, `CreatedAndUpdatedOnMixin`): `name` CharField(160); `workspace` FK (CASCADE, related `teams`); UNIQUE_TOGETHER (`name`,`workspace`); ordering (`name`,`id`); `get_parent()` = workspace; generic relation `role_assignments`; property `default_role_uid` = uid of the team's workspace-scope RoleAssignment or None (list queries annotate `_annotated_default_role_uid`).

**TeamSubject** (`HierarchicalModelMixin`, trashable-with-parent mixin "team", `CreatedAndUpdatedOnMixin`): generic subject (`subject_type` FK ContentType, `subject_id` int db-indexed), `team` FK (CASCADE, related `subjects`); ordering id; indexes on `-created_on` and (`team`,`-created_on`) named `ent_ts_team_created_idx`. `get_parent()` = team. Only subject type `auth.User` is supported as a team member (constant `SUPPORTED_SUBJECT_TYPES = ("auth.User",)`); teams cannot nest. A subject can be a member of many teams. Memberships are removed when the user leaves the workspace or the user is deleted (also those in trashed teams).

**WorkspaceScopedInvitation** (`CreatedAndUpdatedOnMixin`): `invitation` FK core `WorkspaceInvitation` (CASCADE, related `scoped_invitations`); generic `scope` (`scope_type` FK ContentType related `+`, `scope_id`); `role` FK Role (CASCADE). UNIQUE (`invitation`,`scope_id`,`scope_type`) `scoped_invitation_scope_uniqueness`. Ordering id.

**WorkspaceTeamInvitation** (`CreatedAndUpdatedOnMixin`): `invitation` FK WorkspaceInvitation (CASCADE, related `team_invitations`), `team` FK Team (CASCADE, related `invitations`). UNIQUE (`invitation`,`team`) `team_invitation_team_uniqueness`. Ordering id.

Default roles sync: after `migrate` (post_migrate handler `sync_default_roles_after_migrate`, guarded by try/except when models missing) the system, under a table lock, creates/updates the built-in roles and makes each role's `operations` exactly equal to the code-defined sets (adds missing, removes extra), creating missing `Operation` rows (uid names = operation `type`), sets `name = "role.<UID>"`, `default=True`, `hidden` per the hidden list. Built-in roles (uids): `ADMIN`, `BUILDER`, `EDITOR`, `COMMENTER`, `VIEWER`, `READ_ONLY` (hidden), `NO_ACCESS`, `NO_ROLE_LOW_PRIORITY`, `FIELD_PERMISSION_EDITOR` (hidden, internal marker for field-permission feature; never effective in RBAC computation; excluded from every role-assignment read except by the field permission manager).

### 2.4 Role model: roles, hierarchy and exact operation sets

Roles are strictly nested (each higher role = all operations of the lower role + extra): NO_ACCESS (empty) < READ_ONLY (hidden, derived) < VIEWER < COMMENTER < EDITOR < BUILDER < ADMIN. `NO_ROLE_LOW_PRIORITY` ("No role") has an EMPTY operation set and is a structural marker (see rules). `FIELD_PERMISSION_EDITOR` is empty/internal. Meanings (English UI strings, locale keys `roles.*`): Admin [msg: role description: full configuration and editing of workspaces and applications]; Builder [msg: role description: full configuration and editing of applications]; Editor [msg: role description: edits data but cannot configure applications or workspaces]; Commenter [msg: role description: reads and comments only]; Viewer [msg: role description: read-only]; No access "Can't access anything."; No role [msg: help text: default workspace role comes from the teams].

Extra hooks: `READ_ONLY` is never assigned; it is injected automatically (see rule 5) and exists only so that ancestors of an object a user has access to remain navigable. Its op set = the NO_ACCESS ops (empty, plus personal-view op if configured) + the 11 operations in the first table below. The VIEWER role starts from READ_ONLY's set.

Special configurable op: `database.table.create_and_use_personal_view` is added to the role named by setting `BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED` (env, default `viewer`, upper-cased; must be one of ADMIN, BUILDER, EDITOR, COMMENTER, VIEWER, NO_ACCESS, NO_ROLE_LOW_PRIORITY else `ImproperlyConfigured`) and therefore also to every role above it in the chain. (If set to NO_ACCESS, READ_ONLY and everyone above gets it.)

Any operation type registered in core but NOT listed below is held by nobody except in the cases other managers allow (e.g. staff-only settings) - i.e. it is denied for every role incl. ADMIN. Operations of other features listed below (agents, snapshots, audit log, field permissions, automatic snapshots, assistant, listen-to-restricted-view, identities...) belong to those features but their role membership is defined here.

Role-set summary: the operation tables below are cumulative ("lowest role holding it"). A role holds an operation iff its rank >= the lowest role. The table rows are the COMPLETE list (316 operation types + the configurable personal-view op).

Team operations (enterprise): `enterprise.teams.create_team`, `...team.read`, `...list_teams`, `...team.update`, `...team.delete`, `...team.restore`, `...create_subject`, `...read_subject`, `...list_subjects`, `...delete_subject`. Their context scopes: team ops use `team` scope; `list_teams`, `create_team` use workspace; `list_subjects` is a team op whose `object_scope_name="team_subject"`; `read_subject`/`delete_subject` use `team_subject` context; `list_teams` has `object_scope_name="team"`. Role operations (enterprise): `workspace.assign_role` (workspace context, UPDATE on workspace), `workspace.read_role`, `application.read_role`, `application.update_role` (application ctx), `database.table.read_role`, `database.table.update_role` (table ctx), `database.table.view.read_role`, `database.table.view.update_role` (view ctx).

Role-assignable scope map (setting `GET_ROLE_ASSIGNABLE_OBJECT_MAP` can override the dict; default):

| Scope type (object scope registry name) | READ operation (list/read assignments) | UPDATE operation (assign/remove) |
|---|---|---|
| `workspace` | `workspace.read_role` | `workspace.assign_role` |
| `application` | `application.read_role` | `application.update_role` |
| `database_table` | `database.table.read_role` | `database.table.update_role` |
| `database_view` | `database.table.view.read_role` | `database.table.view.update_role` |

Only ADMIN holds all eight (every role operation is admin-only). Subject types allowed in role assignments, in priority order: `["auth.User", "baserow_enterprise.Team"]` (setting `ALLOWED_SUBJECT_TYPE_BY_PRIORITY`). Constants: `NO_ACCESS_ROLE_UID="NO_ACCESS"`, `READ_ONLY_ROLE_UID="READ_ONLY"`, `NO_ROLE_LOW_PRIORITY_ROLE_UID="NO_ROLE_LOW_PRIORITY"`. Free (non-billable) roles originally: COMMENTER, VIEWER, NO_ACCESS, NO_ROLE_LOW_PRIORITY (billing irrelevant in rebuild; frontend `getIsBillable` flags may be dropped).

#### 2.4.1 Operation -> lowest role (complete)

#### Introduced at READ_ONLY (hidden) and all roles above

| Operation type | Lowest role holding it |
|---|---|
| `application.read` | READ_ONLY |
| `database.list_tables` | READ_ONLY |
| `database.table.list_views` | READ_ONLY |
| `database.table.read` | READ_ONLY |
| `enterprise.teams.list_teams` | READ_ONLY |
| `workspace.create_mcp_endpoint` | READ_ONLY |
| `workspace.list_applications` | READ_ONLY |
| `workspace.mcp_endpoint.delete` | READ_ONLY |
| `workspace.mcp_endpoint.read` | READ_ONLY |
| `workspace.mcp_endpoint.update` | READ_ONLY |
| `workspace.read` | READ_ONLY |

#### Introduced at VIEWER and above

| Operation type | Lowest role holding it |
|---|---|
| `agent_application.delete_conversation` | VIEWER |
| `agent_application.read_conversations` | VIEWER |
| `agent_application.restore_conversation` | VIEWER |
| `assistant.chat` | VIEWER |
| `builder.page.list_workflow_actions` | VIEWER |
| `builder.page.workflow_action.read` | VIEWER |
| `dashboard.data_source.dispatch` | VIEWER |
| `dashboard.data_source.read` | VIEWER |
| `dashboard.list_data_sources` | VIEWER |
| `dashboard.list_widgets` | VIEWER |
| `dashboard.widget.read` | VIEWER |
| `database.table.field.read` | VIEWER |
| `database.table.field_rules.read_field_rules` | VIEWER |
| `database.table.list_fields` | VIEWER |
| `database.table.list_row_names` | VIEWER |
| `database.table.list_rows` | VIEWER |
| `database.table.listen_to_all` | VIEWER |
| `database.table.read_adjacent_row` | VIEWER |
| `database.table.read_row` | VIEWER |
| `database.table.read_view_order` | VIEWER |
| `database.table.run_export` | VIEWER |
| `database.table.view.decoration.read` | VIEWER |
| `database.table.view.filter.read` | VIEWER |
| `database.table.view.filter_group.read` | VIEWER |
| `database.table.view.group_by.read` | VIEWER |
| `database.table.view.list_aggregations` | VIEWER |
| `database.table.view.list_decoration` | VIEWER |
| `database.table.view.list_fields` | VIEWER |
| `database.table.view.list_filter` | VIEWER |
| `database.table.view.list_group_bys` | VIEWER |
| `database.table.view.list_rows` | VIEWER |
| `database.table.view.list_sort` | VIEWER |
| `database.table.view.listen_to_all_restricted_view` | VIEWER |
| `database.table.view.read` | VIEWER |
| `database.table.view.read_adjacent_row` | VIEWER |
| `database.table.view.read_aggregation` | VIEWER |
| `database.table.view.read_field_options` | VIEWER |
| `database.table.view.read_row` | VIEWER |
| `database.table.view.sort.read` | VIEWER |
| `enterprise.teams.team.read` | VIEWER |

#### Introduced at COMMENTER and above

| Operation type | Lowest role holding it |
|---|---|
| `database.table.create_comment` | COMMENTER |
| `database.table.delete_comment` | COMMENTER |
| `database.table.list_comments` | COMMENTER |
| `database.table.read_row_history` | COMMENTER |
| `database.table.restore_comment` | COMMENTER |
| `database.table.update_comment` | COMMENTER |
| `database.table.view.create_comment` | COMMENTER |
| `database.table.view.delete_comment` | COMMENTER |
| `database.table.view.list_comments` | COMMENTER |
| `database.table.view.restore_comment` | COMMENTER |
| `database.table.view.update_comment` | COMMENTER |

#### Introduced at EDITOR and above

| Operation type | Lowest role holding it |
|---|---|
| `agent_application.approve_tool_calls` | EDITOR |
| `agent_application.create_conversation` | EDITOR |
| `agent_application.create_message` | EDITOR |
| `agent_application.update_conversation` | EDITOR |
| `database.table.create_row` | EDITOR |
| `database.table.delete_row` | EDITOR |
| `database.table.field.workflow_action.dispatch` | EDITOR |
| `database.table.import_rows` | EDITOR |
| `database.table.move_row` | EDITOR |
| `database.table.restore_row` | EDITOR |
| `database.table.update_row` | EDITOR |
| `database.table.view.can_receive_notification_on_submit_form_view` | EDITOR |
| `database.table.view.create_row` | EDITOR |
| `database.table.view.delete_row` | EDITOR |
| `database.table.view.move_row` | EDITOR |
| `database.table.view.read_default_values` | EDITOR |
| `database.table.view.restore_row` | EDITOR |
| `database.table.view.update_row` | EDITOR |
| `enterprise.teams.list_subjects` | EDITOR |
| `enterprise.teams.read_subject` | EDITOR |
| `workspace.list_workspace_users` | EDITOR |

#### Introduced at BUILDER and above

| Operation type | Lowest role holding it |
|---|---|
| `agent_application.read_configuration` | BUILDER |
| `application.create_integration` | BUILDER |
| `application.create_user_source` | BUILDER |
| `application.delete` | BUILDER |
| `application.duplicate` | BUILDER |
| `application.integration.delete` | BUILDER |
| `application.integration.read` | BUILDER |
| `application.integration.restore` | BUILDER |
| `application.integration.update` | BUILDER |
| `application.list_integrations` | BUILDER |
| `application.list_user_sources` | BUILDER |
| `application.order_integrations` | BUILDER |
| `application.order_user_sources` | BUILDER |
| `application.read_trash` | BUILDER |
| `application.restore` | BUILDER |
| `application.update` | BUILDER |
| `application.user_source.authenticate` | BUILDER |
| `application.user_source.delete` | BUILDER |
| `application.user_source.login` | BUILDER |
| `application.user_source.read` | BUILDER |
| `application.user_source.restore` | BUILDER |
| `application.user_source.update` | BUILDER |
| `automation.create_workflow` | BUILDER |
| `automation.list_workflows` | BUILDER |
| `automation.node.delete` | BUILDER |
| `automation.node.duplicate` | BUILDER |
| `automation.node.read` | BUILDER |
| `automation.node.restore` | BUILDER |
| `automation.node.update` | BUILDER |
| `automation.order_workflows` | BUILDER |
| `automation.publish_workflow` | BUILDER |
| `automation.workflow.create_node` | BUILDER |
| `automation.workflow.delete` | BUILDER |
| `automation.workflow.duplicate` | BUILDER |
| `automation.workflow.list_nodes` | BUILDER |
| `automation.workflow.order_nodes` | BUILDER |
| `automation.workflow.read` | BUILDER |
| `automation.workflow.restore` | BUILDER |
| `automation.workflow.update` | BUILDER |
| `builder.create_domain` | BUILDER |
| `builder.create_page` | BUILDER |
| `builder.domain.delete` | BUILDER |
| `builder.domain.publish` | BUILDER |
| `builder.domain.read` | BUILDER |
| `builder.domain.update` | BUILDER |
| `builder.list_domains` | BUILDER |
| `builder.list_pages` | BUILDER |
| `builder.order_domains` | BUILDER |
| `builder.order_pages` | BUILDER |
| `builder.page.create_data_source` | BUILDER |
| `builder.page.create_element` | BUILDER |
| `builder.page.create_workflow_action` | BUILDER |
| `builder.page.data_source.delete` | BUILDER |
| `builder.page.data_source.dispatch` | BUILDER |
| `builder.page.data_source.read` | BUILDER |
| `builder.page.data_source.restore` | BUILDER |
| `builder.page.data_source.update` | BUILDER |
| `builder.page.delete` | BUILDER |
| `builder.page.duplicate` | BUILDER |
| `builder.page.element.delete` | BUILDER |
| `builder.page.element.read` | BUILDER |
| `builder.page.element.restore` | BUILDER |
| `builder.page.element.update` | BUILDER |
| `builder.page.list_data_sources` | BUILDER |
| `builder.page.list_elements` | BUILDER |
| `builder.page.order_data_sources` | BUILDER |
| `builder.page.order_elements` | BUILDER |
| `builder.page.read` | BUILDER |
| `builder.page.restore` | BUILDER |
| `builder.page.update` | BUILDER |
| `builder.page.workflow_action.delete` | BUILDER |
| `builder.page.workflow_action.dispatch` | BUILDER |
| `builder.page.workflow_action.order` | BUILDER |
| `builder.page.workflow_action.restore` | BUILDER |
| `builder.page.workflow_action.update` | BUILDER |
| `builder.theme.update` | BUILDER |
| `dashboard.create_data_source` | BUILDER |
| `dashboard.create_widget` | BUILDER |
| `dashboard.data_source.delete` | BUILDER |
| `dashboard.data_source.update` | BUILDER |
| `dashboard.update_slug` | BUILDER |
| `dashboard.update_widget_layout` | BUILDER |
| `dashboard.widget.delete` | BUILDER |
| `dashboard.widget.restore` | BUILDER |
| `dashboard.widget.update` | BUILDER |
| `database.create_table` | BUILDER |
| `database.data_sync.get` | BUILDER |
| `database.data_sync.list_jobs` | BUILDER |
| `database.data_sync.list_properties` | BUILDER |
| `database.data_sync.sync_table` | BUILDER |
| `database.order_tables` | BUILDER |
| `database.table.create_field` | BUILDER |
| `database.table.create_public_view` | BUILDER |
| `database.table.create_view` | BUILDER |
| `database.table.create_webhook` | BUILDER |
| `database.table.delete` | BUILDER |
| `database.table.duplicate` | BUILDER |
| `database.table.field.delete` | BUILDER |
| `database.table.field.delete_related_link_row_field` | BUILDER |
| `database.table.field.duplicate` | BUILDER |
| `database.table.field.read_permissions` | BUILDER |
| `database.table.field.restore` | BUILDER |
| `database.table.field.update` | BUILDER |
| `database.table.field.update_permissions` | BUILDER |
| `database.table.field_rules.set_field_rules` | BUILDER |
| `database.table.formula.type` | BUILDER |
| `database.table.list_webhooks` | BUILDER |
| `database.table.order_views` | BUILDER |
| `database.table.restore` | BUILDER |
| `database.table.update` | BUILDER |
| `database.table.view.create_decoration` | BUILDER |
| `database.table.view.create_filter` | BUILDER |
| `database.table.view.create_filter_group` | BUILDER |
| `database.table.view.create_group_by` | BUILDER |
| `database.table.view.create_sort` | BUILDER |
| `database.table.view.decoration.delete` | BUILDER |
| `database.table.view.decoration.update` | BUILDER |
| `database.table.view.delete` | BUILDER |
| `database.table.view.duplicate` | BUILDER |
| `database.table.view.filter.delete` | BUILDER |
| `database.table.view.filter.update` | BUILDER |
| `database.table.view.filter_group.delete` | BUILDER |
| `database.table.view.filter_group.update` | BUILDER |
| `database.table.view.group_by.delete` | BUILDER |
| `database.table.view.group_by.update` | BUILDER |
| `database.table.view.prioritize_group_bys` | BUILDER |
| `database.table.view.prioritize_sortings` | BUILDER |
| `database.table.view.restore` | BUILDER |
| `database.table.view.sort.delete` | BUILDER |
| `database.table.view.sort.update` | BUILDER |
| `database.table.view.update` | BUILDER |
| `database.table.view.update_default_values` | BUILDER |
| `database.table.view.update_field_options` | BUILDER |
| `database.table.view.update_public` | BUILDER |
| `database.table.view.update_slug` | BUILDER |
| `database.table.webhook.delete` | BUILDER |
| `database.table.webhook.read` | BUILDER |
| `database.table.webhook.test_trigger` | BUILDER |
| `database.table.webhook.update` | BUILDER |
| `identity.bind` | BUILDER |
| `identity.create_scoped` | BUILDER |
| `workspace.create_application` | BUILDER |
| `workspace.create_token` | BUILDER |
| `workspace.list_identities` | BUILDER |
| `workspace.list_integrations` | BUILDER |
| `workspace.order_applications` | BUILDER |
| `workspace.read_trash` | BUILDER |
| `workspace.run_airtable_import` | BUILDER |
| `workspace.token.read` | BUILDER |
| `workspace.token.update` | BUILDER |
| `workspace.token.use` | BUILDER |

#### Introduced at ADMIN only

| Operation type | Lowest role holding it |
|---|---|
| `application.create_snapshot` | ADMIN |
| `application.empty_trash` | ADMIN |
| `application.list_snapshots` | ADMIN |
| `application.read_automatic_snapshot_schedule` | ADMIN |
| `application.read_role` | ADMIN |
| `application.snapshot.delete` | ADMIN |
| `application.snapshot.restore` | ADMIN |
| `application.update_automatic_snapshot_schedule` | ADMIN |
| `application.update_max_snapshots` | ADMIN |
| `application.update_role` | ADMIN |
| `builder.domain.restore` | ADMIN |
| `database.table.read_role` | ADMIN |
| `database.table.update_role` | ADMIN |
| `database.table.view.read_role` | ADMIN |
| `database.table.view.update_role` | ADMIN |
| `enterprise.teams.create_subject` | ADMIN |
| `enterprise.teams.create_team` | ADMIN |
| `enterprise.teams.delete_subject` | ADMIN |
| `enterprise.teams.team.delete` | ADMIN |
| `enterprise.teams.team.restore` | ADMIN |
| `enterprise.teams.team.update` | ADMIN |
| `identity.create` | ADMIN |
| `identity.delete` | ADMIN |
| `identity.update` | ADMIN |
| `invitation.delete` | ADMIN |
| `invitation.read` | ADMIN |
| `invitation.update` | ADMIN |
| `invitation_link.delete` | ADMIN |
| `invitation_link.update` | ADMIN |
| `workspace.assign_role` | ADMIN |
| `workspace.create_integration` | ADMIN |
| `workspace.create_invitation` | ADMIN |
| `workspace.create_invitation_link` | ADMIN |
| `workspace.delete` | ADMIN |
| `workspace.empty_trash` | ADMIN |
| `workspace.export` | ADMIN |
| `workspace.integration.delete` | ADMIN |
| `workspace.integration.restore` | ADMIN |
| `workspace.integration.update` | ADMIN |
| `workspace.list_audit_log_entries` | ADMIN |
| `workspace.list_invitation_links` | ADMIN |
| `workspace.list_invitations` | ADMIN |
| `workspace.order_integrations` | ADMIN |
| `workspace.read_automatic_snapshot_schedule` | ADMIN |
| `workspace.read_role` | ADMIN |
| `workspace.read_snapshot_settings` | ADMIN |
| `workspace.restore` | ADMIN |
| `workspace.update` | ADMIN |
| `workspace.update_automatic_snapshot_schedule` | ADMIN |
| `workspace.update_snapshot_settings` | ADMIN |
| `workspace_user.delete` | ADMIN |
| `workspace_user.update` | ADMIN |

### 2.5 Role resolution rules (behaviour the role manager must implement)

Inputs per (actor, workspace): the actor's stored workspace role (users/identities: `WorkspaceUser.permissions`; unknown uid -> NO_ACCESS), RoleAssignments of the actor (scopes application/table/view; the workspace-scope row is ignored for users), the actor's team memberships (teams of the same workspace, trashed teams excluded; trashed users' memberships excluded), RoleAssignments of those teams (workspace/application/table/view scopes). Assignments with role NO_ROLE_LOW_PRIORITY or the internal role are ignored for scoped assignments (only meaningful at workspace level). Assignments whose scope object no longer exists, or belongs to a snapshotted application, or whose subject is trashed, are ignored.

Produce an ordered list `[(scope, [roles])]`, workspace first, then scopes ordered by scope-type level (application < table < view, i.e. higher in the hierarchy first), then scope id.

1. **Closest-ancestor rule**: for a context object, among the scopes that include the context (the context itself, its table/application/workspace ancestors) the MOST specific scope present in the list wins; its roles replace less specific ones. Default when nothing matches = [NO_ACCESS]. A context that is not in the workspace gets NO_ACCESS only (so everything denied).
2. **Actor-over-team precedence**: on one scope, the actor's own role assignment wins over team assignments (priority by subject type order: user first, team second); only same-priority roles accumulate.
3. **Team union**: when there is no own role on a scope (or at workspace level the own stored role is NO_ROLE_LOW_PRIORITY), the roles of ALL the actor's teams on that scope apply together and their operation sets are UNIONED (most permissive wins). At workspace level the team roles apply only if the own role is the "fallback" role NO_ROLE_LOW_PRIORITY; if the user has a real stored workspace role (anything else, incl. NO_ACCESS) it is canonical and team workspace roles are ignored. If no team provides one, a fallback user at workspace level resolves to NO_ACCESS.
4. **Admin precedence** (cannot be locked out): if the actor's OWN (not via team) role is ADMIN on a scope (stored workspace role ADMIN, or an own RoleAssignment ADMIN on application/table/view), then the actor is ADMIN on that scope and everything inside it and every lower-scope entry is dropped (a team's NO_ACCESS or lower role there has no effect). A workspace-level own ADMIN reduces the list to a single workspace entry (actor is admin everywhere; `get_permissions_object` returns the admin operation set with no exceptions). An ADMIN role granted via a team behaves like any role: it applies on its scope and a more specific role still wins.
5. **Reverse inheritance (READ_ONLY injection)**: if the actor holds, on a scope that is a DESCENDANT of the context, any role other than NO_ACCESS, then READ_ONLY is added (union) to the context's roles. So holding a role on a table makes its database, application and workspace readable/listable (navigation operations only). This extra role is not considered by rule 1.
6. A check is allowed iff the operation name belongs to the union of operation sets of the computed roles for that context. For `get_permissions_object` the per-operation `default` is computed from the workspace entry's roles, and `exceptions` are the context object ids where the answer differs because of a lower scope (a lower scope that allows while default denies becomes an inclusion/exception; a lower scope that denies while default allows becomes an exception; reverse-inheritance adds exceptions of the parent objects for READ_ONLY operations). Lower scopes override higher ones when resolving ids (process scopes top-down; a lower scope wins). `use_object_scope=True` variants use the operation's `object_scope` instead of `context_scope` (used for queryset filtering).

Examples (also in RBAC guide): BUILDER on workspace + VIEWER on table T => builder everywhere except viewer on T and what is inside T. Actor NO_ACCESS on workspace + EDITOR on table T => EDITOR on T, VIEWER-like navigation (READ_ONLY) on its database, application and workspace, no access elsewhere. Actor with workspace NO_ROLE_LOW_PRIORITY in team T1 (COMMENTER on workspace) and T2 (BUILDER on workspace) => BUILDER.

### 2.6 Handlers / services

`RoleAssignmentHandler` (module `baserow_enterprise.role.handler`) public behaviour:
* `get_role_by_uid(uid, use_fallback=False)` (alias MEMBER->BUILDER; missing -> `Role.DoesNotExist` or NO_ACCESS with fallback), `get_role_by_id`.
* `get_roles_per_scope(workspace, actor)` / `_for_actors` / `_for_workspaces`: resolution per 2.5, cached in `local_cache` per request keyed by actor/workspace; cache is cleared by `assign_role`/`remove_role` (decorator `clear_roles_from_local_cache`). Batching APIs exist so listing many workspaces costs a constant number of queries.
* `get_computed_roles(roles_per_scope, context, cache)`.
* `assign_role(subject, workspace, role=None, scope=None, send_signals=True)`: role None => remove; scope defaults to workspace; user/identity at workspace scope => stored in membership (`_store_workspace_role`), otherwise `update_or_create` RoleAssignment and fire `role_assignment_created` / `role_assignment_updated`. `remove_role`: user at workspace scope => set NO_ACCESS; otherwise delete the row and fire `role_assignment_deleted`.
* `assign_role_batch(workspace, new_role_assignments, send_signals)` (loop of assign_role). `assign_role_batch_for_user(user, workspace, [NewRoleAssignment(subject, role, scope)], check_role_permissions=True)`: (a) raises `CannotAssignRoleToSelf` if any subject is the acting user (user subject with same id), on ANY scope; (b) every subject type must be in `ALLOWED_SUBJECT_TYPE_BY_PRIORITY` else `SubjectUnsupported`; every subject must belong to the workspace (`subject_type.are_in_workspace`) else `SubjectNotExist`; (c) every scope must be a child of the workspace else `ScopeNotExist`, and role-assignable (`is_role_assignable_scope`: an Application must have `get_type().is_user_managed`; the shared hidden application holding workspace integrations can't get roles) else `ScopeNotExist`; (d) the actor must hold the UPDATE operation for each distinct scope (from the map in 2.4) else `PermissionDenied`; (e) then batch assign. Role None in an item removes.
* `get_role_assignments(workspace, scope)`: assignments on that scope (excluding trashed subjects), plus synthesized (unsaved) assignments for users' workspace roles when scope = workspace.
* `get_effective_access(workspace, scope, subjects=None)` -> list of `EffectiveAccess(subject, role, source_scope, teams)` for every user/identity (never teams) with access on `scope`: the role = the max-operation-count role among the roles resolved from the most specific scope that includes `scope`, excluding NO_ACCESS; subjects resolving to no access, or who only reach it by reverse inheritance, are omitted; `source_scope` = the scope the role comes from (the given scope or an ancestor); `teams` = empty when the subject holds the role itself (own role at that scope; at workspace level: stored role is not NO_ROLE_LOW_PRIORITY), otherwise the teams (name,id sorted) holding that role on that scope that the subject belongs to. `get_visible_effective_access_team_ids(user, workspace, effective_access)` = ids of the teams whose members the user may list (`enterprise.teams.list_subjects` on the team, batched).
* `get_subject_role_assignments(user, workspace, subjects)` -> per subject a list of `SubjectRoleAssignment(role_assignment, scope, parent_scopes, locked_by)`: roles on applications, tables and views only (not workspace, not NO_ROLE_LOW_PRIORITY/internal), skipping trashed scopes or scopes with a trashed parent, skipping views that are not `restricted` ownership (only restricted views carry view roles; view ownership type id `"restricted"`, premium/enterprise feature "view ownership"), keeping only scopes whose READ role operation the user holds, `parent_scopes` = ancestors from outermost excluding workspace (a database's parent application is not duplicated), `locked_by` = the workspace if the subject (user/identity) is stored ADMIN, else the first ancestor application/table on which the subject themselves hold an own ADMIN role (a team's admin role never locks); sorted by lower-cased names of [parents..., scope]. `count_subject_role_assignments` returns len() per subject (empty dict when role manager not active).
* Scoped invitations: `check_scoped_invitation_permissions(user, workspace, scope, operation="UPDATE"|"READ")` (scope must be role-assignable, not the workspace, a child of the workspace -> else `ScopeNotExist`; then the user needs the READ/UPDATE role operation for the scope type); `create_scoped_invitation(user, workspace, email, role, scope)`; `get_scoped_invitations(workspace, scope)`, `get_scoped_invitation(id)` (`ScopedInvitationDoesNotExist`), `update_scoped_invitation(user, scoped_invitation, role)`, `delete_scoped_invitation`, `get_readable_scoped_invitations(user, workspace, invitation_ids)` (only scopes whose READ role op the user holds; skipping trashed scopes or inside trashed parents), `assign_scoped_invitation_roles(invitation, user)`.
* Scoped invitation links: `get_scoped_invitation_links(workspace, scope)`, `get_scoped_invitation_link(id)`, `create/update/delete_scoped_invitation_link`, `is_supported_invitation_link_scope(scope)` (views only if restricted), `get_role_raised_by_invitation_link(user, link)`.

#### Scoped invitation behaviour
* `create_scoped_invitation`: normalise the email (lowercase/normalised); if a pending `WorkspaceInvitation` for (workspace,email) exists keep its `permissions`, otherwise use `NO_ROLE_LOW_PRIORITY`; call `CoreHandler.create_workspace_invitation(user, workspace, email, permissions)` (this sends the invitation email, raises `WorkspaceUserAlreadyExists` if the address already belongs to a member, which must be given the role directly); then `update_or_create` the `WorkspaceScopedInvitation` for (invitation, scope) with the role (re-inviting to the same scope updates the role; one invitation can carry several scopes).
* On `workspace_invitation_accepted` (signal receiver in role app): for each scoped invitation create a role assignment for the new user on the scope with the role; scopes that are deleted or trashed are skipped (person still joins). Role-assignment signals are sent (default `send_signals=True`).
* Update/delete require the scope to still exist and not be trashed (`ScopeNotExist`) and the UPDATE role op on the scope.
* Role of a scoped invitation: any non-hidden role (the API accepts any `RoleField`), the frontend omits NO_ACCESS for invitations.

#### Scoped invitation link behaviour
* Created by someone holding the UPDATE role op on the scope (so scope admins, not only workspace admins). `scope` must be application/table/view; view only when restricted (`ScopeNotExist` otherwise); role must be valid in the workspace (`InvalidWorkspaceRole`) and NOT NO_ACCESS or NO_ROLE_LOW_PRIORITY (`InvalidWorkspaceRole`); instance signups must allow invitation links (`WorkspaceInvitationLinkSignupsDisabled`). Stored as core `WorkspaceInvitationLink(workspace, created_by, permissions=<role uid>, name, scope)`. Update: role (same validation), name, password (`""` removes; core `InvitationLinkPasswordField`). Delete: people who joined keep their role. Update/delete need the scope not trashed.
* Joining through the link (core flow driven by `InvitationLinkScopeType`, type = scope type name): newcomers join with workspace role NO_ROLE_LOW_PRIORITY (`get_newcomer_permissions`) and get the link's role on the scope (`give_role` -> `assign_role`); existing members get the role only if it would raise their effective role on that scope (`get_raised_role` = their current role uid, or "NO_ACCESS", only when link role operation set is a strict superset of the current one; else None so no lowering ever happens). `is_usable` requires the scope exists, supported, and neither it nor a parent is trashed. `get_manage_permission_checks` = [UPDATE role op on scope]. `get_scope_data` adds `{id, name}` plus `type` (application type, e.g. "database") for applications, and `table_name` for views.

### 2.7 REST API (all under `/api/`, enterprise URL include; JWT auth; workspace membership enforced)

Role app (`/api/role/`, namespace `baserow_enterprise.api.role`):

| Method | Path | operation_id | Body / query | Success | Errors |
|---|---|---|---|---|---|
| POST | `/role/{workspace_id}/` | assign_role | body `{subject_id:int>=1, subject_type:"auth.User"\|"baserow_enterprise.Team", role: uid\|null, scope_id:int>=1, scope_type: object-scope type name}`; null/omitted role = remove | 200 `RoleAssignment` or 204 when removed | 400 ERROR_USER_NOT_IN_GROUP, ERROR_REQUEST_BODY_VALIDATION, ERROR_CANT_ASSIGN_ROLE_TO_SELF, ERROR_LAST_ADMIN_OF_GROUP, ERROR_SUBJECT_TYPE_UNSUPPORTED; 404 ERROR_SCOPE_DOES_NOT_EXIST, ERROR_GROUP_DOES_NOT_EXIST, ERROR_OBJECT_SCOPE_TYPE_DOES_NOT_EXIST, ERROR_SUBJECT_TYPE_DOES_NOT_EXIST, ERROR_SUBJECT_DOES_NOT_EXIST, ERROR_ROLE_DOES_NOT_EXIST; 403 permission denied |
| GET | `/role/{workspace_id}/` | list_role_assignments | query `scope_id`, `scope_type` (both required together; omitted entirely -> validation error as written: both fields are required by the serializer, workspace scope is not assumed by the serializer even though description says so) | 200 list of `RoleAssignment` for that scope | as above; requires the scope-type READ role op on the scope |
| POST | `/role/{workspace_id}/batch/` | batch_assign_role | body `{items:[<same item as assign_role>]}` | 200 list (RoleAssignment or null for removals) in request order | + 400 ERROR_DUPLICATE_ROLE_ASSIGNMENTS (duplicates by (subject_id,subject_type,scope_id,scope_type); message lists indexes) |
| GET | `/role/{workspace_id}/effective-access/` | list_effective_access | query `scope_id`,`scope_type` (scope must be role-assignable type, the workspace itself or child of workspace) | 200 list of `{subject_type, subject_id, user_type, role, source_scope_type, source_scope_id, through_teams, teams:[{id,name}]}`; `teams` limited to teams whose members the requester may list; `through_teams` true if role comes from teams even if none visible | 400 USER_NOT_IN_GROUP, validation; 404 scope/group/scope type; requires READ role op on scope |
| GET | `/role/{workspace_id}/subject-role-assignments/` | list_subject_role_assignments | query `subject_type` (user/identity/team), `subject_id`, `limit` (default 10, max 100), `offset` | 200 paginated `{count,next,previous,results:[{scope_type,scope_id,name,type,parents:[{scope_type,scope_id,name}],role,locked_by:{scope_type,scope_id,name}\|null}]}`; `type` = application type or view type, null for table | 404 ERROR_GROUP_DOES_NOT_EXIST, ERROR_SUBJECT_DOES_NOT_EXIST; requester needs `subject_type.options_list_operation_type` (list workspace users / list teams) on the workspace |
| GET | `/role/{workspace_id}/invitations/` | list_scoped_invitations | query `scope_id`,`scope_type` | 200 list of `{id, invitation_id, email, role, scope_id, scope_type, created_on}` | requires READ role op |
| POST | `/role/{workspace_id}/invitations/` | create_scoped_invitation | body `{email, role, scope_id, scope_type, captcha_token?}`; invitation rate throttle applied (slot released if request fails >=400); captcha validated as for workspace invitations | 200 invitation | 400 USER_NOT_IN_GROUP, ERROR_GROUP_USER_ALREADY_EXISTS, ERROR_CAPTCHA_VERIFICATION_FAILED, validation; 404 scope/group/scope-type/role |
| PATCH | `/role/invitations/{scoped_invitation_id}/` | update_scoped_invitation | body `{role}` | 200 | 404 ERROR_SCOPED_INVITATION_DOES_NOT_EXIST, ERROR_SCOPE_DOES_NOT_EXIST, ERROR_ROLE_DOES_NOT_EXIST |
| DELETE | `/role/invitations/{scoped_invitation_id}/` | delete_scoped_invitation | | 204 | same |
| GET | `/role/{workspace_id}/invitation-links/` | list_scoped_invitation_links | query scope_id, scope_type | 200 list `{id, workspace, name, slug, permissions, scope_id, scope_type, has_password, created_on}` | |
| POST | `/role/{workspace_id}/invitation-links/` | create_scoped_invitation_link | body `{name?<=255, permissions: role uid, scope_id, scope_type}` | 200 link | 400 ERROR_WORKSPACE_INVITATION_LINK_SIGNUPS_DISABLED, ERROR_INVALID_WORKSPACE_ROLE; 404 scope/role/group |
| PATCH | `/role/invitation-links/{invitation_link_id}/` | update_scoped_invitation_link | body `{name?, permissions?, password?}` | 200 | + ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST (404) |
| DELETE | `/role/invitation-links/{invitation_link_id}/` | delete_scoped_invitation_link | | 204 | |

Error codes (module `baserow_enterprise/api/errors.py`): ERROR_TEAM_NAME_NOT_UNIQUE (400, [msg: error: team name already used in the workspace]), ERROR_TEAM_DOES_NOT_EXIST (404), ERROR_TEAM_INVITATION_DOES_NOT_EXIST (404), ERROR_SUBJECT_DOES_NOT_EXIST (404 [msg: error: subject not found]), ERROR_SUBJECT_TYPE_UNSUPPORTED (400), ERROR_SUBJECT_BAD_REQUEST (400 [msg: error: an id or an email is needed]), ERROR_SUBJECT_NOT_IN_GROUP (400 [msg: error: subject is not in the team's workspace]), ERROR_ROLE_DOES_NOT_EXIST (404), ERROR_SCOPE_DOES_NOT_EXIST (404), ERROR_OBJECT_SCOPE_TYPE_DOES_NOT_EXIST (404), ERROR_SUBJECT_TYPE_DOES_NOT_EXIST (404), ERROR_DUPLICATE_ROLE_ASSIGNMENTS (400), ERROR_CANT_ASSIGN_ROLE_EXCEPTION_TO_ADMIN (400 [msg: error: no role exception under an ADMIN scope] - listed in docs; keep the code defined), ERROR_CANT_ASSIGN_ROLE_TO_SELF (400 [msg: error: cannot assign yourself a role]), ERROR_LAST_ADMIN_OF_GROUP (400 [msg: error: cannot remove the last admin]), ERROR_SCOPED_INVITATION_DOES_NOT_EXIST (404). `RoleField` serializer accepts the role uid (natural key); hidden roles are rejected; unknown role -> ERROR_ROLE_DOES_NOT_EXIST. Exceptions: `RoleNotExist, ScopeNotExist, SubjectNotExist, SubjectUnsupported, RoleUnsupported, ScopedInvitationDoesNotExist, CannotAssignRoleToSelf, DuplicateRoleAssignments`. The "last admin" rule is enforced by core when changing the stored workspace role of a user (not by RoleAssignment rows).

Teams app (`/api/teams/`, namespace `baserow_enterprise.api.teams`). Note the original URL regexes are unanchored at the start: `workspace/<id>/` etc.

| Method | Path | operation_id | Body / query | Success | Errors |
|---|---|---|---|---|---|
| GET | `/teams/workspace/{workspace_id}/` | workspace_list_teams | query `search` (name icontains), `sorts` (name or subjects, "-" prefix desc) | 200 list `TeamListResponse` | 404 ERROR_GROUP_DOES_NOT_EXIST; needs `enterprise.teams.list_teams` on workspace |
| POST | `/teams/workspace/{workspace_id}/` | workspace_create_team | body `{name<=160, default_role?: uid\|null, subjects?: [{subject_type:"auth.User", subject_id?:int, subject_user_email?:email}]}`; omitted default_role = NO_ACCESS; null = no role; unknown extra fields rejected | 200 `TeamResponse` | 400 ERROR_USER_NOT_IN_GROUP, ERROR_SUBJECT_BAD_REQUEST, ERROR_TEAM_NAME_NOT_UNIQUE, ERROR_SUBJECT_NOT_IN_GROUP, ERROR_SUBJECT_TYPE_UNSUPPORTED; 404 ERROR_GROUP_DOES_NOT_EXIST, ERROR_SUBJECT_DOES_NOT_EXIST, ERROR_ROLE_DOES_NOT_EXIST; needs `enterprise.teams.create_team` |
| GET | `/teams/{team_id}/` | get_team | | 200 `TeamResponse` | 404 ERROR_TEAM_DOES_NOT_EXIST; needs `enterprise.teams.team.read` |
| PUT | `/teams/{team_id}/` | update_team | same body as create; `subjects` omitted keeps members, provided replaces the member set (adds new, removes missing; trashed members preserved); omitted default_role = NO_ACCESS (!) | 200 | + ERROR_TEAM_NAME_NOT_UNIQUE; needs `enterprise.teams.team.update` |
| DELETE | `/teams/{team_id}/` | delete_team | | 204 (trashed, restorable) | 400 ERROR_CANNOT_DELETE_ALREADY_DELETED_ITEM; 404; needs `enterprise.teams.team.delete` |
| GET | `/teams/{team_id}/subjects/` | list_team_subjects | | 200 `[{id, subject_id, subject_type:"auth.User", team}]` | needs `enterprise.teams.list_subjects` |
| POST | `/teams/{team_id}/subjects/` | create_subject | body `{subject_type, subject_id | subject_user_email}` (email lookup only if subject type supports it) | 200 team subject | 400 ERROR_SUBJECT_NOT_IN_GROUP, ERROR_SUBJECT_TYPE_UNSUPPORTED, ERROR_SUBJECT_BAD_REQUEST; 404 team/subject; needs `enterprise.teams.create_subject` |
| GET | `/teams/{team_id}/subjects/{subject_id}/` | get_subject | | 200 | needs `enterprise.teams.read_subject` on that membership |
| DELETE | `/teams/{team_id}/subjects/{subject_id}/` | delete_subject | | 204 | needs `enterprise.teams.delete_subject`; ERROR_CANNOT_DELETE_ALREADY_DELETED_ITEM |
| GET | `/teams/{team_id}/invitations/` | list_team_invitations | | 200 `[{id, invitation_id, email, team_id, created_on}]` | needs `enterprise.teams.list_subjects` on team AND `workspace.list_invitations` |
| POST | `/teams/{team_id}/invitations/` | create_team_invitation | body `{email, captcha_token?}` (invitation throttle + captcha as above) | 200 team invitation | 400 ERROR_USER_NOT_IN_GROUP, ERROR_GROUP_USER_ALREADY_EXISTS, ERROR_CAPTCHA_VERIFICATION_FAILED |
| DELETE | `/teams/{team_id}/invitations/{team_invitation_id}/` | delete_team_invitation | | 204 (only the team link is removed; workspace invitation stays) | 404 ERROR_TEAM_INVITATION_DOES_NOT_EXIST |
| GET | `/teams/{team_id}/invitation-links/` | list_team_invitation_links | | 200 `[{id, workspace, team_id, name, slug, has_password, created_on}]` | needs create_subject on team AND `workspace.create_invitation_link` |
| POST | `/teams/{team_id}/invitation-links/` | create_team_invitation_link | body `{name?}` | 200 | 400 ERROR_WORKSPACE_INVITATION_LINK_SIGNUPS_DISABLED |
| PATCH | `/teams/{team_id}/invitation-links/{invitation_link_id}/` | update_team_invitation_link | body `{name?, password?}` at least one else validation error [msg: error: provide either a name or a password for the link] | 200 | 404 ERROR_WORKSPACE_INVITATION_LINK_DOES_NOT_EXIST |
| DELETE | `/teams/{team_id}/invitation-links/{invitation_link_id}/` | delete_team_invitation_link | | 204 | |

`TeamResponse`: `{id, name, workspace, created_on, updated_on, default_role (uid|null), subject_count, subject_sample:[{subject_id, subject_type, subject_label, user_type, team_subject_id}] (10 most recent members)}`; list variant adds `role_assignment_count` (number of roles on apps/tables/restricted views readable by requester; null when roles not active). All team endpoints accept the client-session-id header for websocket sender exclusion.

Also existing core payloads extended by member/invitation data registries:
* `GET /workspaces/{id}/users/` rows gain `teams: [{id,name}]` (non-trashed teams), `role_uid`, `highest_role_uid` (highest role across all scopes, incl. teams), `role_assignment_count`, `team_workspace_role: {role_uid, teams:[{id,name}]} | null` (only for members whose stored role is NO_ROLE_LOW_PRIORITY and only when requester holds `workspace.read_role`; role resolved by effective access on the workspace; teams limited to visible ones); `role_uid`/`highest_role_uid`/`role_assignment_count` only for requesters holding `workspace.list_workspace_users`. Admin users list gains `highest_role_uid`.
* `GET /workspaces/{id}/invitations/` rows gain `scopes: [{scope_type, scope_id, name, role}]` (readable scopes only) and `teams: [{id,name}]` (teams the requester may read, non-trashed).
* Workspace invitation/user `permissions` accepts any non-hidden role uid valid via `raise_if_invalid_workspace_role`.

### 2.8 Signals and websocket events
Python signals (`baserow_enterprise.signals`): `team_created`, `team_updated`, `team_deleted`, `team_restored`, `team_subject_created`, `team_subject_deleted`, `role_assignment_created`, `role_assignment_updated`, `role_assignment_deleted` (+ unrelated `field_permissions_updated`, `agent_participation_rule_updated`).
Receivers: role-assignment created/updated/deleted -> core `permissions_updated(subject, workspace)`; `workspace_user_updated` with changed permissions -> `permissions_updated`; `team_deleted`/`team_restored` -> `permissions_updated(subject=team)`. `permissions_updated` receiver -> after commit `broadcast_to_users(user_ids, {"type":"permissions_updated","workspace_id": id})` for all users included in the subject (a team's users include trashed-memberships' users); this is the only websocket message type of the feature. Additional receivers: when a user gets NO_ACCESS / NO_ROLE_LOW_PRIORITY as workspace role, a role assignment is created/updated with those roles, or deleted, or a team is deleted, a Celery task `unsubscribe_subject_from_tables_currently_subscribed_to_task(subject_id, subject_type_name, scope_id, scope_type_name, workspace_id)` runs after commit and removes websocket table-page subscriptions of the affected users (a team => all its users) who no longer have `database.table.listen_to_all`/read access (uses the role manager to recheck).

### 2.9 Teams behaviours
* Create: licence none; name unique per workspace (IntegrityError -> `TeamNameNotUnique`); creates members in the same transaction (each subject validated: supported type, lookup allowed by the subject type, subject in the workspace -> else errors above), then assigns `default_role` as RoleAssignment(team, workspace scope) (None => none). `bulk_create_subjects(team, subjects, raise_on_missing)` supports `pk` overrides (used by trash/restore flows) and raises `TeamSubjectBulkDoesNotExist`.
* Update: rename; if `subjects` given diff members; duplicates of a removed subject are all removed; trashed memberships untouched; then assign default role (`None` removes the role assignment).
* Delete = trash (`TrashHandler.trash(user, workspace, None, team)`) then signal `team_deleted`. Restore = trash restore (operation `enterprise.teams.team.restore`, ADMIN) then `team_restored`. Permanent delete: trash type `team` deletes the row (cascades TeamSubject, WorkspaceTeamInvitation; post_delete deletes team invitation links; role assignments cascade through subject post_delete receiver).
* Team subject delete removes the membership immediately (not trashable on its own) and fires `team_subject_deleted`.
* Team invitations: `create_team_invitation`: needs `enterprise.teams.create_subject` on the team; reuses existing pending workspace invitation (keeps its permissions) else creates one with permissions NO_ROLE_LOW_PRIORITY; one `WorkspaceTeamInvitation` per (invitation, team) (get_or_create). On acceptance (receiver on `workspace_invitation_accepted`): add the user to each non-trashed team of the invitation not already containing them. Delete requires create_subject on the team.
* Team invitation link: type `team`; newcomers get NO_ROLE_LOW_PRIORITY (team gives the role); existing members are added to the team (`adds_member` true if not already in it; `get_raised_role` None); `is_usable` = team exists and not trashed; manage checks = [create_subject on team, `workspace.create_invitation_link`]; `get_scope_data` adds `default_role` (team's workspace role uid).
* Team role semantics: team `default_role` = its workspace-scope RoleAssignment; teams may also get roles on application/table/view scopes through the generic assignment API (subject_type "baserow_enterprise.Team"). A team's workspace role only matters for users whose own role is NO_ROLE_LOW_PRIORITY.
* Team object scope types: `team` (parent `workspace`), `team_subject` (parent `team`); filter by workspace/team.
* Subject type `baserow_enterprise.Team`: display name = team name, queryset excludes trashed (trashed list = `Team.trash`), options query yields `subject_id, subject_type, subject_name, subject_label, subject_email (null), subject_count, subject_user_type (null)` filtered by search/exclude ids/workspace, `options_list_operation_type = enterprise.teams.list_teams`, serializer `{id,name,subject_count}`, `get_users_included_in_subject` = users in team (including trashed memberships), `are_in_workspace` by workspace FK.
* Team action scope type `teams_in_workspace` (`TeamsActionScopeType`, value = workspace scope string + "teams_in_workspace"; request field `integer >=0 nullable`).

### 2.10 Action types (none undoable)
Team: `create_team`, `update_team`, `delete_team`, `create_team_subject`, `delete_team_subject`, `create_team_invitation`, `delete_team_invitation`, `create_team_invitation_link`, `update_team_invitation_link`, `delete_team_invitation_link`. Role: `batch_assign_role` (long description [msg: audit text: role assigned to a subject on a scope (placeholders)] when one assignment; params record previous and new role uid per assignment), `create_scoped_invitation`, `update_scoped_invitation`, `delete_scoped_invitation`, `create_scoped_invitation_link`, `update_scoped_invitation_link`, `delete_scoped_invitation_link`. All register actions (for the action history/audit) in workspace action scope; undo/redo not supported (undoing would add/remove access silently).

### 2.11 Import/export
Serialization processor type `role_assignment_serialization_processors`: on export of an application/table/view scope, when `import_export_config.include_permission_data` is true AND scope belongs to workspace, writes `"role_assignments": [{"subject_id", "subject_type_id" (ContentType pk), "role_id" (Role pk)}]` for the scope (application scope is the base `Application`, view scope the base `View`). On import (duplicate/snapshot restore into the same workspace) with the flag true, re-creates them via `assign_role_batch(send_signals=False)`, skipping subjects that no longer exist. Without the flag (cross-workspace export) nothing is exported/imported (subjects can't be mapped).

### 2.12 Trash
Team is a trashable item (`TeamTrashableItemType`, type `team`, parent workspace, name = team name, restore operation `enterprise.teams.restore`...) with `team_restored` signal after restore. Trashed teams: excluded from `Team.objects`, from role resolution, member data, subject options; role assignments of a trashed team are kept (subject filtered by `get_trashed_subjects_q`). Scopes (application/table/view) that are trashed: assignments/scoped invitations/links on them are kept but hidden and skipped when applied/listed; permanent deletion of the scope deletes them.

### 2.13 Settings / env
* `BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED` (default `viewer`): see 2.4.
* Optional Django settings read with getattr: `NO_ACCESS_ROLE_UID`, `READ_ONLY_ROLE_UID`, `NO_ROLE_LOW_PRIORITY_UID`, `GET_ROLE_ASSIGNABLE_OBJECT_MAP`, `ALLOWED_SUBJECT_TYPE_BY_PRIORITY` (no env binding).
* `PERMISSION_MANAGERS` (settings) contains `"role"`.

### 2.14 Migrations
Enterprise app migrations creating: `Operation`-linked `Role` (+ M2M table), `RoleAssignment`, `Team`, `TeamSubject`, `WorkspaceScopedInvitation`, `WorkspaceTeamInvitation`; data migration/post_migrate sync of default roles (the sync is the source of truth). Legacy: roles named `NO_ROLE` were renamed to `NO_ACCESS` (obsolete; start clean). `Role.hidden` has `db_default=False`. No new columns on core tables.

## 3. Frontend (enterprise module `@baserow_enterprise`, plugin registered in `plugin.js`)

### 3.1 Core frontend extension points (exist in `web-frontend/modules/core`)
| Registry / base class | Core location | Enterprise registration |
|---|---|---|
| `roles` registry (`RoleType`, `AdminRoleType`, `MemberRoleType`; methods `getUid, getIconClass, getName, getDescription, showIsBillable, getIsBillable, getIsDefaultForInvitations, getInvitationSubtitle, isVisible, isDeactivated, getDeactivatedClickModal`, getters `allowedScopeTypes`, `allowedSubjectTypes`) | `core/roleTypes.js`; `workspace._.roles` is built from `$registry.getAll('roles')` (`core/services/roles.js`, no backend roles endpoint) | Replace/extend: `EnterpriseAdminRoleType` (allowedScopeTypes workspace/application/database_table: ADMIN is not offered on a view; the same restriction applies to BUILDER; EDITOR/COMMENTER/VIEWER/NO_ACCESS have no restriction and are offered on views), `EnterpriseMemberRoleType` (hidden when RBAC on = always hidden in rebuild), `EnterpriseBuilderRoleType` (`builder`, uid BUILDER, icon `iconoir-tools`, scopes workspace/application/database_table), `EnterpriseEditorRoleType` (`editor`, `iconoir-edit-pencil`), `EnterpriseCommenterRoleType` (`commenter`, `iconoir-chat-bubble`), `EnterpriseViewerRoleType` (`viewer`, `iconoir-eye-empty`, default role for invitations), `NoAccessRoleType` (`noAccess`, `iconoir-eye-off`), `NoRoleLowPriorityRoleType` (`noRoleLowPriority`, uid NO_ROLE_LOW_PRIORITY, `iconoir-minus`, allowedScopeTypes ['workspace'], allowedSubjectTypes ['auth.User'], invitation subtitle `shareScope.pendingNoWorkspaceRole`). Role types are never "deactivated" in the rebuild (no paid-feature modal). The core `AdminRoleType` must remain usable when enterprise absent. |
| `permissionManager` registry (`PermissionManagerType`, `hasPermission(permissions, operation, context, workspaceId)`) | `core/permissionManagerTypes.js`; store `workspace/getAllPermissions`, mutation `SET_PERMISSIONS`, action `forceFetchPermissions`; `$hasPermission(operation, context, workspaceId)` | `RolePermissionManagerType` type `role` (rule in 2.2; unknown operation => false) and `WriteFieldValuesPermissionManagerType` (separate feature) |
| `workspaceSettingsPage` (`WorkspaceSettingsPageType`) | `core/workspaceSettingsPageTypes.js` | `TeamsWorkspaceSettingsPageType` type `teams`, order 30, name `teamsSettings.teamsTabTitle` ("Teams"), visible iff `$hasPermission('enterprise.teams.list_teams', workspace, workspace.id)`, route `settings-teams` (`/workspace/:workspaceId/settings/teams` under the existing settings route, file `pages/settings/teams.vue`) |
| `subject` registry (`SubjectType` .jsx) | `core/subjectTypes.jsx` | `TeamSubjectType` type `baserow_enterprise.Team`, order 20, icon `baserow-icon-team`, avatar yellow, `holdsRolesDirectly=false`, display "Team"/"Teams", subtitle `subjectType.teamMembers`, `fetchAssignableSubjects` = GET `/teams/workspace/{id}/` |
| `membersPagePlugins` (`MembersPagePluginType`: `mutateMembersTableColumns`, `mutateAdminUsersTableColumns`, `getRowExpansion`, `isDeactivated`) | `database/membersPagePluginTypes.js` | `EnterpriseMembersPagePluginType` type `enterprise_members_columns` |
| `invitationTarget` (`InvitationTargetType`), `invitationRoute` (`InvitationRouteType`), `invitationData` (`InvitationDataType`) | `core/invitationTargetTypes.js`, `invitationRouteTypes.js`, `invitationDataTypes.js` | `ScopeInvitationTargetType` (`scope`), `TeamInvitationTargetType` (`team`), routes `MemberInvitationRouteType` (`member`, name "Invite members", order 0, enabled for `scope` targets), `TeamMembersInvitationRouteType` (`team-members`, name "Team members", order 0, enabled for `team` targets), data types `ScopesInvitationDataType` (`scopes`, order 10) and `TeamsInvitationDataType` (`teams`, order 20) |
| Application / child / view context menu hooks: `getAdditionalApplicationContextComponents`, `getAdditionalApplicationChildContextComponents`, `getAdditionalViewContextComponents` on the plugin; `getRightSidebarWorkspaceComponents` etc. | `core/plugins.js` | Add "Manage members" items (below) |
| Identity extension/settings registries (`identityExtension`, `identitySettings`) | core identities | `EnterpriseTeamsIdentityExtensionType` (`enterpriseTeams`: column "Teams" via `IdentityTeamsCell`, roles column via `EnterpriseRolesIdentityExtensionType`), `EnterpriseTeamsIdentitySettingsType` (`teams`: form field `IdentityTeamsFormField`, payload `{team_ids: [...]}` for identity create/update) |
| Realtime: `registerRealtimeEvents` | `enterprise/realtime.js` | `permissions_updated` -> re-fetch workspace permissions (`workspace/forceFetchPermissions`) and show the "permissions updated" toast (`toast/setPermissionsUpdated`) for the affected workspace |

### 3.2 Services (axios wrappers)
`services/roleAssignments.js`: `assignRole(subjectId, subjectType, workspaceId, scopeId, scopeType, roleUid)` POST `/role/{ws}/`; `assignRoleBatch(workspaceId, items)`; `getRoleAssignments(ws, scopeId, scopeType)`; `getSubjectRoleAssignments(ws, subjectType, subjectId, {offset=0, limit=10})`; `getEffectiveAccess`; `createScopedInvitation(ws, {email, roleUid, scopeId, scopeType, captchaToken})`; `getScopedInvitations`; `updateScopedInvitation(id, roleUid)`; `deleteScopedInvitation`; `getScopedInvitationLinks`; `createScopedInvitationLink(ws, {permissions, scopeId, scopeType, name})`; `updateScopedInvitationLink(id, values)`; `deleteScopedInvitationLink(id)`.
`services/team.js` (extends crud-table base service for `/teams/workspace/{ws}/`): `get`, `fetchAll(ws)`, `create(ws, values)`, `update(id, values)` (PUT), `delete`, `createSubject`, `fetchAllSubjects`, `deleteSubject`, `fetchInvitations`, `createInvitation(teamId,{email,captchaToken})`, `deleteInvitation`, `fetchInvitationLinks`, `createInvitationLink`, `updateInvitationLink`, `deleteInvitationLink`.
Utils: `utils/roles.js filterRoles(roles, {scopeType, subjectType})` keeps visible roles whose allowed scope/subject lists (if arrays) include the given ones; `utils/teamSubjects.js teamSubjectKey(s)` = `"<subject_type>:<subject_id>"`; `utils/subjectRoleAssignments.js getSubjectRoleAssignmentsRowExpansion` (expandable member/identity/team row listing roles on apps/tables/views). `undoRedoConstants.js ENTERPRISE_ACTION_SCOPES.teams_in_workspace(workspaceId) => {teams_in_workspace: workspaceId}` (the teams page sets this undo scope on mount and `null` on unmount).

### 3.3 Pages and flows
1. **Members page** (core page `settings/members`): the role column `permissions` is replaced by `MembersRoleField` bound to `role_uid` (dropdown of `filterRoles(workspace._.roles, {scopeType:'workspace', subjectType:'auth.User'})`; changing calls `assignRole(userId,'auth.User',ws,wsId,'workspace',roleUid)`; optimistic update, revert + error on failure; read-only without `workspace.assign_role`; shows tooltips `membersRoleField.*`: noAccessHelpText [msg: help text: user needs explicit resource access], adminFullAccessHelpText, teamRole ([msg: label: role through a team]), teamRoleHiddenTeams). Columns inserted before `two_factor_auth`: "Teams" (`UserTeamsField`, chips, empty text `userTeamsField.no_records` "No teams") and "Highest role" (`HighestPaidRoleField`, help text); column header help `membersPagePlugin.roleHelpText` [msg: help text: databases and tables may carry overriding roles]. Row expansion lists the member's roles on databases/tables/restricted views (`SubjectRoleAssignmentRows`, paginated 10 at a time with [msg: button: show more roles with a count], remove button `Remove the role on {name}`, role dropdown inline, read-only for own row). Admin users list gets a "Highest role" column.
2. **Teams settings page** `/workspace/:workspaceId/settings/teams`: `TeamsTable` (crud table): header [msg: label: team count in a workspace], button "Create team", search "Search teams", columns Name, Created on, Members (`TeamMembersSummary`: avatar sample, "A and B", [msg: truncated list summary: first names followed by a count of the rest], "Manage members"/"Add members", empty [msg: empty state: team has no members]), Default role (help [msg: help text: databases and tables may carry overriding roles], role chip), role-assignment count expansion; empty state "No teams yet" / [msg: empty state: explains that teams bundle people and identities under one role, such as a department or project]. Row context `EditTeamContext`: "Manage members", "Edit team", "Delete team" (deletion trashes; confirmation). Modals `CreateTeamModal` ("Create team"), `UpdateTeamModal` ("Update {teamName}") share `ManageTeamForm`: fields Name (title "Name"), "Default role" (help [msg: help text: user-specific roles beat team roles], workspace-scope roles only), submit "Save"; subheading [msg: description: teams grant or restrict access in bulk]; name conflict (ERROR_TEAM_NAME_NOT_UNIQUE) shows [msg: error: choose a different name] / [msg: error: team name already used in the workspace]. "Manage members" opens the invitation modal with a `team` target.
3. **Share / invite modal (core InvitationModal driven by targets/routes)**: `ScopeInvitationTarget` for application, table, view (opened from the new "Manage members" context-menu items: application context (needs `application.read_role`), table context (needs `database.table.read_role`, databases only), view context (needs `database.table.view.read_role` AND `view.ownership_type === 'restricted'`)). Title `scopeInvitationTarget.title` "Share {name}"; subtitle [msg: breadcrumb: workspace / database / table]. `MemberInvitationRoute` ("Invite members"): search box (members, identities, teams; or type an email) -> add selection with a role chosen from `filterRoles(roles,{scopeType})` minus NO_ACCESS for new people; list [msg: label: direct access on this object type] with per-row role dropdown and remove (NO_ACCESS confirmation dialog "Give no access?" `shareScope.noAccess*`); pending scoped invitations marked "Invite pending" with revoke ("Invitation revoked"); rows for roles inherited from workspace/database/table ("Also has access", "(inherited)", "From workspace"/"From {level}", counts per role, "Manage workspace roles" link) built from `getEffectiveAccess` + parent role assignments (only for levels the user may read via `$hasPermission`); admin of scope/ancestor shown "Admin" and locked with help `shareScope.scopeAdminHelpText` / `inheritedAdminHelpText`; inviting an email needs workspace invitation permission (`workspace.create_invitation`) else hint `shareScope.workspaceInvitationRequired`; email already invited/assigned/admin shows hints `alreadyInvited`/`alreadyAssigned`/`alreadyAdmin`; captcha support. Target type methods (`InvitationTargetType` contract): `getRoles`, `getNavigationLabel`, `getTitle`, `getSubtitle`, `sendInvitation` (emits bus event `invite-submitted {id: invitation_id, workspace, email}`), `supportsInvitationLinks` (not for unrestricted views), `fetch/create/update/deleteInvitationLink`, `canManageInvitationLinks` (true iff role manager permissions object has default-or-any-exception for any of `application.update_role`, `database.table.update_role`, `database.table.view.update_role`), `getTargetFromInvitationLink`, `getInvitationLinkTargetName` ("{type}: {name}" with [msg: column label: table or view name]), admin/delete warnings (`scopeInvitationTarget.linkAdminWarning`, `linkDeleteWarning`). `TeamInvitationTarget`: no roles; `TeamMembersInvitationRoute` ("Team members"): search members to add or type email ([msg: placeholder: search members to add or type an email]), shows current members ("Members"; empty [msg: empty state: team has no members]/[msg: help text: members receive the team role on everything the team can access]), pending team invitations ("Invite pending", revoke message `teamMembersRoute.invitationRevokedMessage`); links: supported iff user has `enterprise.teams.create_subject` and `workspace.create_invitation_link`; link carries no role (shows the team's role, `teamInvitationTarget.linkRoleHelpText`), admin-team warning when team role is ADMIN.
4. Workspace settings > invitations / invite-links pages (core) show targets via `invitationData` types: scopes "{name} ({type}, {role})", teams "{name} (team)". Invite links page lists scoped links and team links using the targets above.
5. Permissions UI behaviour: after any `permissions_updated` websocket message the permissions are re-fetched and a toast tells the user permissions changed (originally "refresh your page"). All controls guarded by `$hasPermission(op, context, workspaceId)`.

### 3.4 Registries it registers into (summary)
`roles`, `permissionManager`, `workspaceSettingsPage` (name `workspaceSettingsPage`/as in core), `subject`, `invitationData`, `invitationTarget`, `invitationRoute`, `membersPagePlugins`, `identityExtension`, `identitySettings`, realtime events, plus plugin hooks (context items). Plugin hooks to add to the enterprise `plugin.js`: application/table/view context components shown above. SCSS: `manage_team_form`, `subject_role_assignments`, `team_members_summary`, `highest_role_field`, `identities` (BEM, imported through the enterprise `all.scss`; no `<style>` blocks; use `$palette-*`).

### 3.5 i18n key groups (English; see source `locales/en.json` names): `roles.{admin,builder,editor,commenter,viewer,noAccess,noRoleLowPriority}.{name,description}` (strings in 2.4), `createTeamModal`, `updateTeamModal`, `manageTeamModals.subheading`, `manageTeamForm.{submit,nameTitle,roleTitle,roleHelpText}`, `editTeamContext.{manageMembers,edit,remove}`, `teamsTable.{title,createNew,emptyTitle,emptyDescription,nameColumn,createdColumn,subjectsColumn,roleColumn,roleHelpText,search}`, `teamMembersSummary.*`, `subjectSampleField.*`, `teamsSettings.teamsTabTitle`, `teamInvitationTarget.*`, `teamMembersRoute.*`, `scopeInvitationTarget.*`, `invitationDataType.*`, `shareScope.*` (about 45 keys; all texts quoted in section 3.3 plus `roleHeading` "Role", `directAccess`, `emptyTitle` [msg: text: nobody has a role on this object yet], `noInheritedAccess` [msg: text: nobody else has access to this object], `error.title` [msg: error: data could not be fetched]), `memberRolesDatabaseContexItem`/`memberRolesTableContexItem` {label "Manage members", additionalRoles "Additional roles"}, `subjectRoleAssignments.*`, `subjectType.{team,teams,teamMembers}`, `membersRoleField.*`, `membersPagePlugin.roleHelpText`, `userTeamsField.no_records`, `enterpriseIdentities.{teams,noTeams,teamsLoadError,...}`, `membersSettings.membersTable.columns.{role,highestRole,highestRoleHelpText,highestRoleInstanceHelpText,teams}` (core/enterprise). English only.

## 4. MCP / assistant tool surface expected
Operations a user (or the in-app assistant/MCP client) should be able to perform, all through the REST/handler layer above with the same permission checks: list teams (with search/sort), get/create/update/delete (trash) team, list/add/remove team members (by user id or email), invite email to team, create/update/delete team invite links, list roles available (static list: ADMIN, BUILDER, EDITOR, COMMENTER, VIEWER, NO_ACCESS, NO_ROLE_LOW_PRIORITY), assign/remove a role to a user/identity/team on workspace/application/table/restricted view (single and batch), list role assignments of a scope, list effective access of a scope, list roles held by a subject, invite an email with a role on an application/table/view, update/revoke scoped invitations, create/update/delete scoped invitation links. (In the original, role/teams CRUD is not exposed as dedicated MCP tools in this module; only the agents use role checks via `ChatAssistantChatOperationType`.)

## 5. Edge cases, validation, limits
* Nobody (even admin) can assign a role to themselves on any scope (`ERROR_CANT_ASSIGN_ROLE_TO_SELF`); the batch is rejected as a whole.
* Duplicate items in a batch (same subject and scope) => `ERROR_DUPLICATE_ROLE_ASSIGNMENTS` with indexes.
* Roles on views only take effect for restricted views; roles cannot be given on the shared integrations application; workspace role for a user must be a non-hidden valid role; teams cannot be members of teams; team member must belong to the workspace.
* Role uid `MEMBER` is an alias of BUILDER everywhere a role uid is read; unknown stored uid behaves as NO_ACCESS; hidden roles cannot be assigned/listed.
* NO_ROLE_LOW_PRIORITY and the internal role are never effective at application/table/view scope and are excluded from those listings; the frontend limits NO_ROLE_LOW_PRIORITY to workspace scope and users/identities.
* NO_ROLE_LOW_PRIORITY cannot be the role of a scoped invitation link nor NO_ACCESS (`InvalidWorkspaceRole`).
* Scoped invitation to an address that already is a workspace member => `ERROR_GROUP_USER_ALREADY_EXISTS` (assign directly instead).
* Invitation throttle (`WorkspaceInvitationRateThrottle`) on scoped and team invitation creation POSTs; the slot is released if the response is >= 400.
* Team name max 160, unique per workspace via DB unique_together, which also counts trashed teams (a trashed team's name stays reserved).
* Team `PUT` with omitted `default_role` resets the role to NO_ACCESS (frontend always sends it).
* A trashed team's members lose the team's roles immediately (excluded from role resolution); restore brings them back and pushes `permissions_updated`.
* Scope deleted/trashed while invitations pending: skipped on acceptance, hidden in listings, update/delete => `ERROR_SCOPE_DOES_NOT_EXIST`.
* Admin precedence: an own-ADMIN user cannot be restricted below; their lower-scope role rows are listed as "locked_by" and have no effect.
* Pagination: subject-role-assignments default limit 10, max 100.
* Role manager must perform a constant number of queries per request for many workspaces/actors (batched APIs + request `local_cache`).

## 6. Test checklist
Backend: default roles sync (exact operation sets per role from the table; hidden flags; NO_ACCESS/NO_ROLE empty; READ_ONLY set; personal view op follows the env var, invalid env raises); `get_role_by_uid` alias/fallback; role resolution rules (closest ancestor, actor over team, team union, NO_ROLE_LOW_PRIORITY fallback, stored workspace role canonical, admin precedence incl. team admin, reverse inheritance READ_ONLY, trashed teams/subjects/scopes ignored, snapshot apps ignored); `check_multiple_permissions` results and denied default for unlisted operations; `get_permissions_object` default/exceptions/inclusions for mixed scopes and admin; `filter_queryset` and `filter_queryset_for_workspaces` for each case (default allow w/ exceptions, default deny w/ exceptions, deny all); role assignment API (assign, remove 204, batch, duplicates, self-assign, subject not in workspace, scope not in workspace, scope not assignable, permission denied for non-admin, last admin, unsupported subject type); workspace-level user role stored in `WorkspaceUser.permissions` (BUILDER->MEMBER) and legacy rows ignored; cascade deletion of assignments/invitations/links on subject/scope/workspace-user deletion; effective-access endpoint (own vs team source, hidden teams, NO_ACCESS omitted, reverse inheritance omitted); subject-role-assignments (locked_by, trashed parents, unrestricted views excluded, permission-filtered, pagination, sort); scoped invitations (create new/existing invitation, same scope update, accept applies roles, trashed/deleted scope skipped, member already exists error, throttle, captcha, permissions); scoped invitation links (create validation, role restrictions, join as newcomer gets NO_ROLE_LOW_PRIORITY + role, existing member only raised, never lowered, trashed scope unusable, delete keeps members); teams CRUD (unique name, subjects by id/email, not in workspace, unsupported type, update diff semantics, default role set/remove, trash/restore, permanent delete cascade, search/sort/subject_sample/subject_count), team invitations + links + accept flow, member/invitation data types output, permissions_updated websocket on every relevant change, unsubscribe task on losing access, import/export of role assignments with and without `include_permission_data`, team trash type, action registration (not undoable), N+1 query-count tests for role manager.
Frontend: `RolePermissionManagerType.hasPermission` matrix; `filterRoles`; role types (uids, allowed scopes/subjects, visibility); members page role field (optimistic revert), teams table/forms, subject role assignment rows pagination/remove, invitation targets/routes enablement, realtime re-fetch.

## 7. Dependencies on other proprietary features / missing core hooks
* No core hook is missing: every registry and `PermissionManagerType` method used already exists in MIT core (verified above), including `workspace_role_availability`, `InvitationLinkScopeType`, `MemberDataType`/`InvitationDataType`, `SubjectType.has_direct_workspace_roles`, `CoreHandler.get_workspace_role_uid/raise_if_invalid_workspace_role/is_workspace_role_upgrade/get_stored_workspace_role_uid`.
* Core imports from enterprise already exist in `PERMISSION_MANAGERS` only by name (`"role"`, `"write_field_values"`); nothing imports enterprise code from core.
* Cross-feature coupling that the implementer must keep consistent: (a) the default role sets reference operation types owned by other features: agents (`agent_application.*`), assistant (`assistant.chat`), field permissions (`database.table.field.read_permissions/update_permissions`), automatic snapshots, audit log (`workspace.list_audit_log_entries`), `database.table.view.listen_to_all_restricted_view`, row comments (premium), identities, MCP endpoints, data sync, field rules, dashboard, builder, automation. If a referenced operation type does not exist in the rebuild, omit it from the role. (b) `view_ownership` (premium "restricted" views): view roles only apply to restricted views. (c) `write_field_values` / field-permission editor internal role. (d) Seat usage (`get_seat_usage_for_workspace(...).highest_role_per_user_id`) feeds `highest_role_uid` in member data: reimplement as "highest role (by operation count) held by the user across all scopes including teams"; drop billing. (e) premium `LicenseHandler` calls and `RBAC`/`TEAMS` feature constants (`baserow_enterprise.features`) are to be removed or return true.
* Frontend dependencies: core `RoleType`s, `invitation*` registries and modals, `crudTable` components, `Avatar`, identity extension registries.

## 8. Size estimate and suggested order
Backend (~9-11 work items): (1) models + migrations + default role sync + constants; (2) operation types + role/team operation registration; (3) `RoleAssignmentHandler` core (resolution, batch assign, caches) ; (4) `RolePermissionManagerType` incl. permissions object and queryset filtering (largest, most subtle); (5) subject type Team + object scopes + trash type + receivers/signals/tasks; (6) TeamHandler + team API + actions; (7) role API (assign/batch/list/effective access/subject assignments); (8) scoped invitations + links + invitation link scope types + member/invitation data types; (9) import/export processor; (10) websocket/permissions_updated + unsubscribe task; (11) tests (~large). Frontend (~8 items): role types, permission manager, services/utils, members-page column/expansion, teams page + modals, share/invite modal targets/routes/data types, context-menu hooks, realtime + i18n/SCSS. Order: 1,2,3,4 (+ tests for resolution) -> 5,6 -> 7 -> 10 -> 8 -> 9; frontend: role types/permission manager -> members column -> teams page -> share modal.
