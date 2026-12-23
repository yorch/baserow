# Project Memory (fork: yorch/baserow)

Historical context and design decisions for this fork. Keep this updated.

## Fork goals (2026-12-01)

1. Whole repository is MIT. No proprietary or non-MIT code.
2. Paid features (`premium/`, `enterprise/`) are re-implemented as MIT code.
3. No telemetry / phone-home.
4. MCP parity: everything users and admins can do in the UI should be possible via MCP.
5. GitHub CI works on the fork and publishes Docker images to GHCR.
6. README and docs updated.

## Decisions (made by the repo owner)

- **Features to re-implement** (all selected): Premium views & UX (kanban, calendar+iCal,
  timeline, personal views, form survey mode, row coloring), Premium data (row comments +
  mentions, JSON/XML/Excel export, AI field, dashboard charts, hide-logo), Enterprise access &
  security (RBAC, teams, field-level permissions, audit log, SSO SAML/OAuth2/OIDC, secure file
  serve), Enterprise data & builder (data sync, automatic snapshots, data scanner, date
  dependencies, builder extras), plus semantic search, agents (public chat + website widget) and
  a *slimmed-down* AI assistant (chat + core tools; no eval platform, no hosted-docs knowledge base).
- **Legal approach**: Baserow B.V. owns the premium/enterprise code and it cannot be relicensed.
  It is deleted and rebuilt clean-room: spec writers describe *behaviour* (API shape, UX), the
  implementers work from specs and public behaviour, never copying code. Licensing/seat/license
  server machinery is NOT rebuilt: all features are always on.
- **Non-MIT in-repo items**: rewrite `backend/src/advocate` (Apache-2.0) and the Apache-headed
  `circular_reference_checker.py` as original MIT code. Keep the Inter font (OFL) and `docs/`
  (CC BY-SA) with a `THIRD_PARTY_NOTICES.md`.
- **Telemetry**: remove PostHog, Sentry (backend + frontend), baserow.io onboarding/license
  calls, Chatwoot widget, Google Fonts in emails. **Keep OpenTelemetry** (operator-configured,
  off by default).
- **MCP admin**: add staff-scoped MCP endpoints (no workspace) with an `admin` tool group;
  `is_staff` is re-checked on each call.
- **Images**: publish to `ghcr.io/yorch/baserow/<image>` (backend, web-frontend, baserow
  all-in-one, cloudron). Remove Docker Hub / SaaS publishing, project-board and helm-upload workflows.

- **Rebuild strategy: BIG BANG** (owner's choice, 2026-12-02). `premium/` and `enterprise/` were
  deleted in commit 62b51ea6; the tree is MIT-only from there. Implementers rebuild each feature
  from `docs/reimplementation/specs/*.md` ONLY and must never read the deleted code from git
  history (`git show`, `git log -p`, old checkouts of premium/ or enterprise/ paths).
- **Layout of rebuilt features**: one new Django app per feature group under
  `backend/src/baserow/contrib/<name>/` and one Nuxt module per group under
  `web-frontend/modules/<name>/`, each with its own migrations, tests and `locales/en.json`, so
  agents do not collide on shared files. No license gating anywhere: every feature always on.
- Specs were authored by reading the proprietary code (behaviour only); committed under
  `docs/reimplementation/specs/` so later sessions survive container restarts.

## Progress log

- Telemetry removed (backend, frontend); adversarial review done and findings fixed.
- advocate + circular_reference_checker rewritten as MIT code.
- CI publishes to ghcr.io/yorch/baserow/<image>; upstream-only workflows deleted.
- 15 clean-room behavioural specs written.
- premium/ + enterprise/ deleted; core detachment in progress.
- TODO: rebuild features (waves), MCP expansion (incl. staff-scoped admin endpoints), README/docs,
  regenerate e2e fixture dump, decide on built-in templates loading third-party CDNs.

(see git history; one commit per logical group)

### Backend detach (2026-12-02)

- Core backend no longer references `baserow_premium`/`baserow_enterprise`; no licensing code remains.
  `BASEROW_BUILT_IN_PLUGINS` defaults to `[]`; `PERMISSION_MANAGERS` keeps the names of the managers future
  apps register (`view_ownership`, `write_field_values`, `role`) and `permission_manager_type_registry.get_enabled_names()`
  skips names without a registered manager.
- `AIFile` now lives in `baserow.core.generative_ai.ai_file`. View import skips unregistered view types
  (templates still contain kanban/calendar/timeline views). Row metadata example serializer tolerates an empty registry.
- Service permission checks of published (workspace-less) apps fall back to the target table's workspace.
- Tests: `tests/conftest.py` registers stub `kuma`/`ai_fields` AI provider features when the real ones are absent.
  Tests needing a user source type, personal views, AI field, charts or kuma-only handler behaviour were deleted;
  restore them from the parent of the detach commit (they are core tests) when the matching feature is re-implemented.
- `makemigrations --check` reports `FormView.mode` choices drift (survey mode not registered) until survey mode returns.

### ai_field (2026-12-02)

- New app `baserow.contrib.ai_field` (backend) and `web-frontend/modules/ai_field`. The prompt is stored in a core
  `FormulaField` (JSON formula object); other fields are referenced as `get('fields.field_<id>')`.
- `AIFieldType` delegates every cell behaviour to the output's Baserow field type (text -> long_text, choice ->
  single_select) through `_delegating(...)`; the frontend does the same with `DELEGATED_METHODS` in `fieldTypes.js`.
- Converting to AI, or switching output type, recreates the column (values dropped). Non-duplicate imports disable
  auto update. The `user_websocket_id` legacy job column was not recreated.
- Jobs run without a surrounding transaction: only the main thread touches the DB, row values are committed one by one.
- Auto update: `AIFieldScheduledUpdate` rows (debounce queue) + singleton celery task per field + periodic cleanup (5 min).
  Env vars `BASEROW_AI_FIELD_MAX_CONCURRENT_GENERATIONS` (5) and `BASEROW_AI_FIELD_AUTO_UPDATE_DEBOUNCE_TIME` (3).
- API is mounted through a `Plugin` (namespace `ai_field`): `/api/database/fields/<id>/generate-ai-field-values/` (rows)
  and `/api/database/fields/table/<id>/generate-ai-formula/`. View/table generation uses the generic `POST /api/jobs/`.
- The formula form hook is `FormulaFieldType.getAdditionalFormInputComponents`, extended from the ai_field plugin (no core change).
- The stub `ai_fields` feature type was removed from `tests/conftest.py`; the `kuma` stub stays.
- Known gaps: no MCP tools, no multiple-choice output, distribution aggregation not delegated.
- MCP data plane (P0 gaps): list_table_rows takes view_id/filters/order_by/include+exclude fields; added get_row, count_rows,
  aggregate_rows, list_row_history, move_row, update/delete_table (migrated off the legacy services), delete_database/automation/
  workflow/builder/page/data_source/dashboard, trash list/restore (groups `trash_read`/`trash_edit`), more field types + `settings`,
  change_primary_field, duplicate_field, update_view (sharing), duplicate_view, filter/filter-group/group-by/field-options tools,
  duplicate/test workflow and workflow history. `DomainFunctionMCPTool` turns Baserow domain exceptions into input errors.
- MCP quotas: `/mcp` has a fixed-window Redis counter (`BASEROW_MCP_RATE_LIMITS`, default 300/m,6000/h, per endpoint, 429 +
  Retry-After; SSE transport not limited) and results are capped by `BASEROW_MCP_MAX_RESPONSE_CHARS` (`fit_result`).
- MCP gaps left: duplicate_table, import/export, file upload, outputSchema/structuredContent, dedicated decoration tool (row colours
  tools cover it). Legacy `list_databases` kept (LEGACY_DEFAULT_TOOLS and migration 0130 use it).
### view_features app (2026-12-02)

- New app `baserow.contrib.view_features` (backend) / `modules/view_features` (frontend): personal view ownership type,
  `view_ownership` permission manager, form survey mode, row coloring (`left_border_color`, `background_color`
  decorators; `single_select_color`, `conditional_color` value providers). No DB models, no migrations.
  `restricted` ownership type is NOT implemented. Registered via `BASEROW_BUILT_IN_PLUGINS` and the nuxt config.
- Without RBAC every workspace member who can edit the table may create personal views
  (`CreateAndUsePersonalViewOperationType` is re-checked on the table, so a future role manager hooks in there).
  `get_personal_view_lowest_role_allowed()` in `permission_manager.py` is the hook for `BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED`.
- Personal views of a permanently deleted user are removed through the `user_permanently_deleted` signal (`receivers.py`).
- Frontend permission manager returns `null` (no opinion) vs `false`/`true`, matching the registry contract.
- `conditional_color` only persists `colors` (backend serializer drops `default`).
- Core test expectations changed: `test_get_permissions` lists the `view_ownership` entry; ownership error message now lists `'collaborative','personal'`; field type-change
  query counts 9 -> 11 (two extra value providers). `makemigrations --check` is clean again (survey registered).
- Gaps: no MCP tools for these features, survey editor has no field order buttons, survey ignores cover/title/description.
- dashboard_charts (backend `contrib/dashboard_charts`, frontend `modules/dashboard_charts`): grouped-aggregate-rows service, chart/pie_chart widgets, tool types and the `show_logo` endpoint (`PATCH /api/dashboard/{id}/premium/`). Always on, loaded through `BASEROW_BUILT_IN_PLUGINS`. Bucket sorting is done in SQL only (the overflow bucket is always last). `Chart.vue` (`modules/dashboard_charts/components/Chart.vue`) is the shared Chart.js wrapper for the future builder graph element. Frontend `groupedAggregation` types borrow names/compatibility from the core `viewAggregation` types.
### extra_views: kanban, calendar, timeline (2026-12-02)

- App `baserow.contrib.extra_views` (registered in `INSTALLED_APPS`) and Nuxt module `web-frontend/modules/extra_views`.
  Tables use the default `extra_views_*` names (no collision with the old premium tables).
- Core gives no saved sorts to public querysets, so kanban/timeline public endpoints apply them via
  `apply_default_public_sorts`. Type-change hooks (`after_fields_type_change`) were dropped: they broke the core
  query-count test; incompatible types are reported by `ERROR_INCOMPATIBLE_FIELD` when the timeline is listed.
- Kanban/calendar stores ignore realtime row updates for rows that are not loaded (counts are not adjusted).
- Overlay hook for table field rules: registry namespace `timelineFieldRules`, base class
  `@baserow/modules/extra_views/timelineFieldRuleType` (`TimelineFieldRuleType`). Overlays get `rows`
  (`[{item, position:{top}}]`), `fields`, `rule`, `view`, `width`, `height`, `store-prefix` and
  `inject('getRowPosition')`.
- Kanban/calendar views are Options API (they reuse the `viewDecoration` and `viewHelpers` mixins); every other new
  component uses `<script setup>`. The timeline bars are positioned in UTC (forced timezones are not applied yet).
### MCP admin scope and workspace management tools (2026-12-02)

- `MCPEndpoint.workspace` is nullable (migration `core/0147`). A NULL workspace is a staff-scoped "admin" endpoint
  (`scope` property, `SCOPE_WORKSPACE`/`SCOPE_ADMIN` in `core/mcp/constants.py`). Only `is_staff` users can create or
  grant one; a partial unique constraint keeps one OAuth grant per user and client. `MCPEndpointManager` keeps NULL
  workspace endpoints visible, and a `pre_delete` receiver on `Workspace` deletes its endpoints first.
- The tool registry never mixes scopes: `get_enabled_tools(scope)` and `get_allowed_tool(s)` filter by it, and the
  consent API only offers admin tools to staff. Admin tools live in the `admin_*` groups and are `open_world`.
- `is_staff`, `is_active` and `to_be_deleted` are re-checked on every call at two layers: `is_endpoint_usable`
  (auth, also for OAuth tokens) and `admin_tool_execution` (reloads the user from the DB on each tool call).
- Skipped on purpose: impersonation (the REST view returns long-lived JWTs, not a short-lived token), auth provider
  management and admin notifications (not in core), application import (needs an uploaded file), and integration
  credentials (`create_integration` only takes a name and a type).
- Secrets are never returned: AI provider keys (credential-like settings are masked), webhook header values (names
  only) and API token keys (a `key_hint` only).
- Workspace management tools act on the endpoint's workspace and mirror the REST RBAC through the handlers. Tool
  names that could collide with data-plane tools are prefixed (`delete_workspace_application`, ...).
- Frontend: a staff-only "Admin MCP" checkbox in the endpoint form (`scope: "admin"` and no workspace), an admin
  option on the consent page (`admin_available`, `admin_grant`) and scope-filtered tool pickers (`mcpTools.js`).

### data_sync_types: Jira/GitHub/GitLab/HubSpot/local table, PostgreSQL two-way, periodic sync (2026-12-02)

- App `baserow.contrib.data_sync_types` (in `BASEROW_BUILT_IN_PLUGINS`) and Nuxt module `web-frontend/modules/data_sync_types`.
  Periodic interval API: `/api/data-sync/{id}/periodic-interval/` (GET/PATCH, `when` optional, PATCH resets the failure count).
- Core hooks: `DataSyncType.before_enable(workspace=None)`, `rows_deleted(task_context, serialized_rows, data_sync)` on the
  strategy, and `prepare_values` is now also applied in `update_data_sync_table`.
- The PostgreSQL type is overridden (`TwoWayPostgreSQLDataSyncType`, strategy `realtime_push`); the frontend unregisters the core
  `postgresql` type and registers a subclass returning `getTwoWayDataSyncStrategy() === 'realtime_push'`.
- GitHub sync skips pull requests; HubSpot raises `SyncError` (never `StopIteration`). Secrets are never serialized or exported.
- Frontend: shared `DataSyncFieldsForm` (secret fields are `undefined` while updating until protected edit is enabled), icons reuse
  the core `baserow-icon-jira/gitlab/hubspot` and `iconoir-github`. The periodic page converts local time to UTC for `when`.
- Env vars: `BASEROW_ENTERPRISE_PERIODIC_DATA_SYNC_CHECK_INTERVAL_MINUTES`, `BASEROW_ENTERPRISE_MAX_PERIODIC_DATA_SYNC_CONSECUTIVE_ERRORS`.

### Fresh installs only (2026-12-02, owner decision)

- No adopt/upgrade migrations. `baserow/core/migration_guard.py` is connected to `pre_migrate` of the core app and raises a
  `CommandError` when `django_migrations` has rows for `baserow_premium` or `baserow_enterprise`. Docs:
  `docs/installation/fresh-installs-only.md`. Test: `tests/baserow/core/test_migration_guard.py`.
- `database/0231_alter_formview_mode` (generated while survey was unregistered) was deleted; new apps depend on `database/0230_...`.
  `FormView.mode` choices come from a registry (core migration `0086` bakes `form`+`survey`), so `makemigrations --check` is clean as long
  as `view_features` is in `BASEROW_BUILT_IN_PLUGINS` (the default). Never run `makemigrations` with that plugin removed.

### Review wave 1 fixes (2026-12-02)

- Personal view permission manager: the operations it guards are derived from the core operation registry (every operation
  named `database.table.view.*`). Sharing (`update_slug`, `update_public`) and decoration read/list operations are deferred to
  the other managers; all the rest additionally needs `CreateAndUsePersonalViewOperationType` on the table. No enumerated list.
- Private helper names of ai_field / row_comments / extra_views were renamed (`_enqueue_ai_generation`, `run_queued_ai_field_generation`,
  `requeue_stale_ai_field_generations`, `get_supported_generative_model`, `collect_comment_recipients`, `fetch_rows_per_select_option`,
  `fetch_rows_per_day`) and English UI strings of 40+ characters of the new modules were reworded. Keep new copy original.
- extra_views list endpoints share `ExtraViewRowsView` / `PublicExtraViewRowsView` (`extra_views/api/common.py`); a view type only
  implements `build_payload`.
- AI value generation (API view and job `prepare_values`/`run`) requires `UpdateDatabaseRowOperationType` on the table (or the view
  level fallback `UpdateViewRowOperationType` for view runs) through `ai_field/permissions.py`, besides `ListFieldsOperationType`.
- Restored core tests: personal view copy configuration, `test_import_export_view_ownership_type`, `test_field_conversion_ai`
  (marked `disabled_in_ci`). The `*_view_ownership_type` handler tests encode the new semantics: the owner of a personal view can
  use it, every other member is denied; personal views are ordered among themselves only.
- Dashboard logo endpoint classes are `DashboardLogoView` & co; the `/premium/` path, the error code and the env var names stay.
  The iCal PRODID is `-//Baserow//Calendar//EN`.

### semantic_search (2026-12-02)

- Backend app `baserow.contrib.semantic_search` (in `BASEROW_BUILT_IN_PLUGINS`) and Nuxt module
  `web-frontend/modules/semantic_search` (last in `baserowModules`, because it registers into `node` of automation).
- Vectors live in one table per workspace (`database_semantic_search_workspace_<id>_data`, `vector(768)`, HNSW cosine);
  the table is created lazily by the first indexing and dropped with the workspace. Search is hybrid: 0.75 * similarity +
  0.25 * normalized `ts_rank`; exact comparison when the queryset has at most 2000 rows, HNSW otherwise.
- The updater (`search_data_updater_registry`, type `semantic_search`) keeps a nullable `row_id` for full-field updates, which
  a unique constraint can't dedupe, so `_queue_full_field_updates` reuses the queued row. Marks for deleted vectors are rows
  with `deletion_workspace_id`, written on commit and hidden from the default manager.
- `field.semantic_search` is read through `SemanticSearchHandler.get_setting`: models with their own `__getattr__` (AI field)
  raise a plain `AttributeError` for a missing reverse relation. Use `refresh_setting` after changing another field.
- The extension adds `semantic_search_enabled` and `semantic_search_status` to every serialized field, so core tests with
  exact field dicts need those keys. Existing failures unrelated to it: AI field serializer `error`, grouped aggregate
  service type missing in `test_local_baserow_service_type_dispatch_types`.
- The vector SQL (`vector_table.py`, `search.py`) is only covered by `test_vector_search.py`, which is skipped when pgvector
  isn't installed; the updater is tested with the in-memory `fake_vectors` fixture.

## builder_extras (code runner, builder elements, custom code, rows-enter-view webhook, XLS reader)

- App `baserow.contrib.builder_extras` (registered in `BASEROW_BUILT_IN_PLUGINS`) and Nuxt module `web-frontend/modules/builder_extras`.
- The code runner, `code` service/action/node are only registered when `BASEROW_ENTERPRISE_CODE_RUNNER_DEFAULT_TYPE` is non-empty
  (default `wasmtime_quickjs`; `none`/`off`/`disabled` turns them off). Empty env values fall back to the defaults.
- Preview custom-code endpoints live under `/api/builder/preview/<id>/custom-code/` through the core extension list
  `EXTRA_PREVIEW_URLPATTERNS`, because the preview cookie is path scoped. Public ones are `/api/builder_extras/builder/<id>/{css,js,html}/public/`.
- Frontend custom code uses the core plugin hooks `getBuilderApplicationHeaderAddition` (css/js/scripts) and `hasBuilderAuthorCode`; the
  head HTML is fetched in the `builder:render` server hook and added with `useHead` (kept in the payload for the client).
- File input: client size check is `size > max_filesize` (same as the backend). New files go to the multipart `files` map under a fresh uuid.
- vue-i18n treats `{` `}` in messages as placeholders: never put code samples with braces in `en.json`.
- auth_form is owned by the sso agent and is not part of this app.

### sso: instance SSO and application user sources (2026-12-02)

- App `baserow.contrib.sso` (label `sso`) and Nuxt module `web-frontend/modules/sso`. Provides the SAML/OAuth2 (Google, GitHub, Facebook, GitLab, generic)/OIDC auth providers, the admin auth-provider API and page, the `local_baserow` user source type and the `local_baserow_password`/`saml`/`openid_connect` app auth providers.
- SAML issuer matching is strict `entityID` equality. The redirect URL port must match in `get_valid_frontend_url`. The app SAML domain is optional and unique per user source. The SSRF check reuses advocate (`BASEROW_SSO_ALLOW_PRIVATE_ADDRESS` relaxes it). SAML tests need `xmlsec1` and are skipped without it.
- The application-user-limit/seat system is intentionally not implemented. The builder `auth_form` element and the `setup_user_source` MCP tool are deferred: the visitor login components exist but are not wired to an element yet.
- Frontend forms: Vue `extends` does not inherit `setup()`, so GitLab/OIDC forms repeat `useVuelidate`. Forms await `v$.$validate()` on submit; in tests set values through `v$.values.<field>.$model` (direct `values` mutation is not seen by Vuelidate).

### workspace_automation and date_dependency (2026-12-02)

- App `baserow.contrib.workspace_automation` (in `BASEROW_BUILT_IN_PLUGINS`) and Nuxt module `modules/workspace_automation`: automatic snapshot schedules (API `/api/automatic-snapshots/`, hooks via `getSnapshotModalComponents` and `getWorkspaceSnapshotSettingsComponents`) and the admin data scanner (API `/api/admin/data-scanner/`, admin type `data-scanner`). Env var names keep the `ENTERPRISE` prefix. The four snapshot operations are admin-only (appended in `ready()`).
- Scanner regex matching runs in the database; the tsquery prefilter is only used for whole-word patterns, and `_` counts as a word character. A `list_table` scan excludes its own source table.
- App `baserow.contrib.date_dependency` (in `INSTALLED_APPS`) and module `modules/date_dependency`: field rule type `date_dependency`, only end-to-start connections in calendar days (advanced settings are not exposed). Rescheduling uses a recursive CTE for the edges plus a Python DFS; neighbours' `field_rules_are_valid` is only refreshed on their own edits or a full recalculation. Core field rule handlers now call `collector.add_starting_rows` on row updates.

### rbac: roles and teams (2026-12-02)

- App `baserow.contrib.rbac` (label `rbac`, in `BASEROW_BUILT_IN_PLUGINS`) and Nuxt module `web-frontend/modules/rbac` (listed after core in `baserowModules`). No licensing, always on. Default roles are synced by a `post_migrate` hook (`sender.label == "rbac"`) and through `sync_default_roles()`.
- The `role` permission manager resolves per actor: the closest scope wins; own roles beat team roles on the same scope; team roles are unioned; teams only apply on the workspace when the own role is `NO_ROLE_LOW_PRIORITY`; an own ADMIN drops the entries below it. The stored workspace role keeps BUILDER as `MEMBER`; the API and frontend map it. `load_workspace_roles_for_actors` loads many actors in a constant number of queries (the core batched check test depends on it).
- Subject/scope names in the API: `auth.User`, `baserow_enterprise.Team` (kept so the subject type name is stable); `application`, `database_table`, `database_view`. Views only carry roles for ownership type `restricted`, which does not exist, so view scopes answer `ERROR_SCOPE_DOES_NOT_EXIST` and the view "Manage members" item is never shown.
- Generic foreign keys have no cascade: `post_delete` receivers remove the role assignments of deleted users, teams and scopes. Only non-undoable actions are registered.
- Identities start with `NO_ACCESS` when this app is installed, so the core identity tests that assume `MEMBER` (and the basic permission tests that expect 400/200 for members) describe the basic manager and fail with rbac installed by design.
- MCP: 16 team and role tools in `rbac/mcp.py` (no name collisions with core tools).
- Frontend: the core members page keeps its own `permissions` role column, replaced by `MembersRoleField` (which maps `MEMBER` to `BUILDER` and emits core's `edit-role-context`, so core does the update). `RbacMemberRoleType` is registered under the same type as core's and is hidden. The invitation routes reuse core's `InviteInput`, `ScopeAccessList` and the `emailInvitations` mixin (options API on purpose). `realtime.js` handles `permissions_updated`.
- Known gaps: the "Give no access?" confirmation, the effective-access "From workspace" counts and the workspace roles link of the share modal are not built; the identities table has no role-assignment expansion because the identity list does not send `role_assignment_count`; the invitation links settings page names scoped links `#<id>` because the link serializer sends no scope name; restricted views are not implemented.
### access_security: field permissions, audit log, secure file serve (2026-12-02)

- App `baserow.contrib.access_security` (label `access_security`, in `BASEROW_BUILT_IN_PLUGINS`) and Nuxt module `modules/access_security`. API: `/api/field-permissions/<field_id>/`, `/api/audit-log/`, `/api/admin/audit-log/`, `/api/secure-files/<signed>` (not under `/api/enterprise/`). Audit log env var names keep the `ENTERPRISE` prefix.
- Core has no RBAC or teams: field roles map workspace ADMIN to Admin and MEMBER to Builder+Editor (`role_resolution.get_role_levels_for_uid` is the hook for a future RBAC). The CUSTOM role only supports `auth.User` subjects, stored in `FieldPermissionsSubject`. Unrestricted fields give no opinion in the permission manager. The three operations are admin-only (appended to `BasicPermissionManagerType.ADMIN_ONLY_OPERATIONS`).
- Audit log entries are written synchronously by an `action_done` receiver; legacy column names were not kept. Admin MCP tools: `admin_list_audit_log`, `admin_export_audit_log`, `admin_get_audit_log_export`.
- Known gaps: undoing a CUSTOM role that has hidden out-of-workspace subjects may raise `SubjectNotExist`; no team subjects; no assistant routing for `list_audit_log`; the frontend subjects selector is a plain checkbox list and its vitest could not be run without node_modules.
### agents: public chat, website widget, participation rules (2026-12-02)

- App `baserow.contrib.agents` (label `agents`, in `BASEROW_BUILT_IN_PLUGINS`) and Nuxt module `web-frontend/modules/agents` (last in `baserowModules`). It adds the `public_chat` and `website_widget` channel types on top of the core `agent` channels, the participation rules (chat / approve / continue) and the row comment agent tools.
- Plugin urls are mounted flat: `/api/agent/public-chat/<slug>/...` (anonymous, header `Baserow-Agent-Chat-Authorization: JWT <token>`), the stream at `/api/chat-runs/agent-public-chat/<slug>/stream/` (registered with `register_async_stream_path`), and `/api/agent/<id>/permissions/...`. Visitors only receive `text.delta`, `run.baseline`, `run.replay_unavailable` and `run.finished`; every other record becomes a heartbeat.
- Tokens are bound to the slug and the password hash, so changing the password invalidates them. The conversation token carries a `conversation` claim. The password is only ever stored hashed and never serialized; export keeps the hash only for same-instance duplicates (not templates, not with `exclude_sensitive_data`); imports are disabled copies with a new slug.
- No RBAC or teams exist in this fork, so participation roles are `EDITOR` (every member, default for chat/approve), `ADMIN`, `CUSTOM` (named users only) and `NOBODY` (default for continue, refused for approve). Anyone who may update the agent (any workspace member) may edit the rules. `permission_manager.py` replaces the core `agent_participation` manager and delegates unruled `continue` checks to `super()`.
- The widget script (`assets/website_widget.js`, shipped through `MANIFEST.in`) is built per request: config is injected, `</` is escaped, the text colour follows WCAG luminance, the iframe loads lazily and the chat page posts `baserow-agent-chat:close` to the parent on Escape.
- MCP tools: `list/create/update/delete_agent_channel(s)`, `get/update_agent_participation`, `list_agent_participation_options` (groups `agent_channels_read|edit|delete`). Agent tools `list/search/create_row_comments` need `COMMENT`; the pinned tool-name test in `tests/baserow/contrib/agent/test_tools.py` ignores modules of this app.
- Frontend: sections `channels` and `permissions` in the START group; the public page is `/public/agent-chat/:slug` (`?embedded=true` for the widget iframe) and renders messages as plain text on purpose. The visitor's tokens live in `localStorage` per slug; failed sends retry with the same key/uuid. The `permissions_updated` websocket event refetches the workspace permissions.
- Deferred: the row-comment-posted agent trigger (no service type for it in the rebuild), per-IP throttling of the anonymous endpoints, tool presentation types for the row comment tools. No new env vars. Known unrelated failures: core agent `test_configuration_is_served_only_by_the_agent_endpoints` (semantic_search action type) and `test_redoc` (AI field `error`).
### assistant ("Kuma") (2026-12-02)

- App `baserow.contrib.assistant` (label `assistant`, in `INSTALLED_APPS`) and Nuxt module `modules/assistant`. API mounted at `/api/assistant/` (not the root). `POST chat/<uuid>/messages/` returns 201 `{run, human_message}`; the frontend follows the run through core `chatRuns/follow` (no custom SSE, no `register_async_stream_path`). Extra run events: `navigation` (`{location, origin_tab_id}`) and `chat.title` (`{title}`).
- Tools are NOT re-created: `AssistantToolBox` (`tools.py`) turns every enabled workspace `FunctionMCPTool` of `mcp_tool_registry` (except `off_by_default`) into a pydantic-ai tool, so MCP and the assistant stay in step. Only `navigate` and `ask_user` are assistant-only; `ask_user` is a plain tool that asks the model to end its turn with the question (not a deferred call). No MCP tools were added by this app.
- The model history (`AssistantChat.message_history`) is kept compact: only (prompt, final answer) pairs, last 20 messages. Tool steps are saved in `AssistantChatMessage.artifacts["steps"]`. Undo uses the run's `action_group_id` plus the sender's `ClientSessionId`.
- `KumaAIProviderModelFeatureType.resolve_model` returns `(AssistantModel|None, source)`; the legacy env model (`BASEROW_ASSISTANT_LLM_MODEL`, aliases `BASEROW_ENTERPRISE_ASSISTANT_LLM_MODEL`, `UDSPY_LM_MODEL`) is used only when nothing is configured; a selected-but-unavailable model never falls back. Readiness is judged from `last_test_capabilities["tools"]` (no live probe at send time).
- Deferred: approvals, inline service-filter prompt, dashboard prompt, onboarding, `generate_formula`, agent-builder tools, per-message undo button beyond the latest group.

### Security review of waves 2-3 (2026-12-02)

- Field permission levels map the rbac workspace uids too (`BUILDER` -> builder+editor, `EDITOR` -> editor). Scoped (database/table) and team-only roles are still not taken into account there.
- The public chat endpoints answer for widget slugs as well (the widget iframe is the chat page); only `widget.js` requires a widget.
- builder_extras custom JS, external scripts and head HTML follow `$isAuthorCodeRestricted` (only stylesheets are added on a web frontend hostname). The QuickJS wrapper runs inside an IIFE so `__std`/`__emit` are not reachable from user code.
### Documentation rewrite (2026-12-02)

- README and `docs/` describe the MIT fork: `docs/features.md` (feature list and app mapping), `docs/mcp/index.md` (tool groups generated from the
  registries, staff-scoped admin scope, limits), `docs/development/ci-cd.md` (GitHub Actions + GHCR) and the configuration reference (new "Additional
  backend variables" section). Install guides use `ghcr.io/yorch/baserow/<image>`; the Helm chart is installed from `deploy/helm/baserow` (no Helm repo).
- Removed `docs/plugins/custom-client-scripts.md` and its env var row: `BASEROW_EXTRA_CLIENT_SCRIPT_URLS` is not implemented in the fork.
- Docs still mentioning premium/enterprise on purpose: `docs/technical/template-marketplace/content-rules.md`, `docs/testing/*`, `docs/decisions/*` (historical).
- Dead settings left in code/compose: `BASEROW_OSS_ONLY`, `BASEROW_SEAT_USAGE_JOB_CRONTAB`, `BASEROW_ROLE_USAGE_QUEUE`, `LICENSE_AUTHORITY_CHECK_TIMEOUT_SECONDS`.

### Clean-room pass and security hardening (2026-12-02)

- UI copy of 40+ characters in the sso, rbac, date_dependency, builder_extras, workspace_automation, agents and assistant locale files was reworded again
  (keys unchanged), `docs/reimplementation/specs/*.md` no longer quote UI strings (they say `[msg: ...]` with a description) and the private helpers named
  in the review were renamed (`runEmbeddedScripts`, `teamSubjectKey`, `_store_workspace_role`, `assistantIsUsable`, `assistantHasModel`, `runNoticeKey`,
  `openAssistantLocation`, `useChannelList`, `useVisitorChat`, `listPermittedIntervals`, `formatSchedule`). Keep new copy original.
- agents: the participation manager no longer grants `continue` by itself: a passing rule still needs the rbac decision for `agent_application.create_message`
  and "admin" rules resolve the workspace admin role through rbac, teams included (`agents/rbac_bridge.py`; without rbac the membership is used).
  The `allowed` list of its permissions object follows the same rule. Public chat `auth` and `conversations` (start) endpoints are throttled per IP and slug
  (`BASEROW_AGENT_PUBLIC_CHAT_AUTH_THROTTLE_RATE` 10/m, `..._START_THROTTLE_RATE` 30/h; empty disables).
- SAML: a provider with a domain only accepts assertions whose email has that domain; every assertion id is accepted once (cache until it expires, 5 min to 24 h).
  OIDC: `email_verified` is only trusted when the `email` claim equals the used email and the claim is present and true, otherwise the email counts as unverified
  (so providers without `email_verified` can't sign in new or existing users).
- assistant: only read-only MCP tools are offered unless `BASEROW_ASSISTANT_ALLOW_WRITE_TOOLS` is true (no approval step exists yet).
- access_security: with rbac installed the field permission levels come from the effective roles on the table of the field (table/database roles and team roles).
- rbac: contexts that aren't scope types are judged by their nearest known parent and denied when there is none; roles of another workspace are refused by the
  handlers (assignments, scoped invitations and links) and by `RoleField` when the serializer context has a `workspace`.
### Cleanup, e2e and MCP coverage (2026-12-02)

- Removed the dead licensing leftovers: `.gitlab-ci.yml`, `.gitlab/`, the `ci-check-startup-*-oss-only` recipes, `BASEROW_OSS_ONLY`, `BASEROW_SEAT_USAGE_JOB_CRONTAB`, `BASEROW_ROLE_USAGE_QUEUE`, `LICENSE_AUTHORITY_CHECK_TIMEOUT_SECONDS`, `BASEROW_EXTRA_CLIENT_SCRIPT_URLS` and the unused `requests-futures` dependency. Cloudron manifest points at the fork (contact email is a noreply placeholder). The helm `embeddings` image is published to `ghcr.io/<repo>/embeddings` by `.github/workflows/publish-embeddings-image.yml`. The DigitalOcean doc describes mirroring from GHCR.
- e2e: the `premium/` and `enterprise/` folders, `@enterprise` tags and the licence shim are gone (specs live under `database/`, `agent/`, `dashboard/`). `e2e-tests/fixtures/e2e-db.dump` still has to be regenerated with `just e2e db-dump` (not possible without the stack). The dashboard API route `/dashboard/<id>/premium/` is kept because the backend uses it. `restricted_view.spec` targets a feature that is not implemented.
- New MCP tools, built with `core/mcp/factory.py::build_tool_type(area, kind, name, title, function)` (a `DomainFunctionMCPTool` in the `database`, `workspace_management` or `admin` area): snapshot schedules and admin data scans (`workspace_automation`), date dependency, row comment update/delete, export types and table exports (`database/tools/exports.py`), AI field value generation (open world), semantic search status/search/enable/reindex, and admin auth providers (`sso`, secrets are masked). `create_views` accepts `ownership_type="personal"`.
- Skipped on purpose: dashboard charts (covered by `create_widgets`), kanban/calendar/timeline (covered by `create_views`), agent channels and participation (already in `contrib/agents/mcp.py`), CRUD of the core `AgentApplication` (core, not a rebuilt feature, security sensitive).
- `docs/mcp/index.md` tool tables were completed from the live registry; tests: `test_mcp_tools.py` next to each app plus `database/tools/test_export_tools.py`.

### CI pipeline fixes and settings route (2026-12-11)

- `ci.yml`/`publish-embeddings-image.yml` now trigger and publish on `main` too (branch lists expressed with `contains(fromJSON([...]), github.ref_name)`). Docker images `ci-tested-<sha>` and `develop-latest` are published from `develop`/`main`; `main` also pushes `develop-latest` because the deploy composes pull it.
- e2e database fixture `e2e-tests/fixtures/e2e-db.dump` was generated by `just e2e db-dump`; the recipe now refuses a dump whose `django_migrations` records `baserow_premium`/`baserow_enterprise` (the migration guard rejects it), and its image defaults to `ghcr.io/yorch/baserow/backend:ci` (`BASEROW_BACKEND_CI_IMAGE` / `BASEROW_FRONTEND_CI_IMAGE` overrides).
- `backend/justfile` no longer references deleted `premium/`/`enterprise/` dirs. Under pytest `-n auto`, a missing paths argument silently empty collection (exit 5); keep the path lists real.
- e2e mail: invitations go through celery `djcelery_email_send_multiple`, rate limited to `MAX_EMAILS_PER_MINUTE / CELERY_EMAIL_CHUNK_SIZE` tasks per minute (5 by default). The e2e stack sets `BASEROW_MAX_EMAILS_PER_MINUTE=600`; waits are 60 s and a test gets 120 s. The catcher must be queried with `/api/v2/messages` for diagnostics (a search with an empty query answers 400).
- `/workspace/:id/settings/*` was rendering nothing: the rbac module looked for the `settings` route at the top level of the `pages` list, but it is a child of `root` (`core/routes.js`), so `settings-teams` was never added to the router; `Tabs` then looped resolving the missing route and the page hydrated to a comment. rbac now searches `root.children` and resolves its page file with `resolve()` (`__dirname` is not defined in ESM).
- Role names: `RolesService.get` now yields `role.getName()`. The RBAC names live in the `roles.<type>.name` translations (rbac module); without the name the UI fell back to the raw role uid (`NO_ACCESS`).
- e2e-tests has `tsconfig.json` + `@types/node`; `playwright.config.ts` types `use.nuxt` with `ConfigOptions` (and `fixture: false`); `baserowPage.ts` types `goto` with Playwright's `Response`. `backend/pyproject.toml` has `[tool.pyright]` pointing at the repo-root `.venv` (the justfile keeps the venv there).
- AI field grid cells: `gridViewFieldAI`/`functionalGridViewFieldAI` components render the output type read-only, pass `enableMentions/enableImages: false` for rich text, offer `Generate`/`Regenerate`, and new AI text fields default to rich text in the form (column default stays false). The rich AI cell editor needs a click to focus before typing.
- `daily-backend-tests.yml` has never run successfully in the fork (`startup_failure` on schedule and dispatch); `actionlint` reports no validity error.

### Images: publish permissions, latest on main and manual workflow (2026-12-22)

- `ci.yml` publish jobs pushed `develop-latest` to GHCR with `packages: read` (inherited from upstream's Docker Hub publish), so they failed; now `packages: write`. `main` also moves `latest` for backend, web-frontend, baserow and cloudron.
- New `.github/workflows/publish-images.yml` (`workflow_dispatch`) builds and pushes the four production images without waiting for the test jobs; `publish_rolling` moves `develop-latest`/`latest`.
- Image naming aligned to `ghcr.io/yorch/baserow/<image>` in `justfile` (heroku/render/apache), `docs/development/building-and-running-production-images.md`, `docs/installation/ai-assistant.md`, `docs/installation/configuration.md` and `deploy/all-in-one/docker-compose.yml`; `docker-compose.no-caddy.yml` now uses `BASEROW_VERSION`.
- Public builder serializer crashed with `The field 'password_field_id' was declared on serializer ... but has not been included in the 'fields' option`: `LocalBaserowPasswordAppAuthProviderType` and `SamlAppAuthProviderType` now set `public_serializer_field_overrides` (test in `test_app_auth_provider_types.py`). The other e2e failures predate this change: upstream specs against rebuilt features (closed shadow root widget, `.html-element__editor`, agent permissions UI, "Kuma AI" fixture entry).

### CI on main: E2E shard 1 green-up (2026-12-23)

- `test-e2e` hit the 60 minute job timeout once fewer tests failed fast; raised to 90.
- Custom head HTML of published builder pages is now injected as the raw fragment in SSR (`builder_extras/server/plugins/builderHeadHtml.js`, `event.context.baserowBuilderHeadHtml`) instead of `useHead`, which reordered the tags and dropped the author's order.
- HTML element in the editor gets `.html-element__editor` (the preview iframe ignores pointer events so clicks select the element) and measures the iframe body height, so short content shrinks again.
- Website widget uses an open shadow root (upstream behaviour, still isolated; Playwright can reach it). Assistant sidebar item is "Kuma AI" and the panel shows the spec's status line (thinking/answering/stopping).
- Participation rule labels follow the spec wording ("Who can approve tool calls", "Editors and higher", "Specific users or teams").
- E2E adapted to the fork: agent trigger identity gets VIEWER (RBAC is always on, new identities default to NO_ACCESS), kuma panel selectors target the rebuilt assistant panel, and the conversation audience tests use the inline custom rule (people only) instead of the upstream modal and teams.

### Licensing: MIT-only fork and upstream porting policy (2026-12-23)

- Upstream `baserow/baserow` is not all MIT: `premium/` (PE License) and `enterprise/` (EE License) are proprietary (no copying/merging/publishing/distributing), `docs/` is CC BY-SA 4.0, and only the OSE files outside those directories are MIT Expat. Our fork's `LICENSE` is MIT plus the docs/third-party exceptions.
- PR #2 audit: the cherry-pick of upstream `86168f17` (#6921) had added `enterprise/backend/tests/baserow_enterprise_tests/ws/test_restricted_view_page_ids.py`; removed from history. The fork-side `ai_field` backport (upstream `07b58aa8`, #7106) mirrored premium code (error text, docstrings); rewritten in the fork's own wording (`ERROR_AI_FIELD_READ_ONLY` detail is now "Values cannot be generated for an AI field marked as read-only."), everything else was MIT OSE files. `docs/installation/configuration.md` line from #7067 is CC BY-SA 4.0 like the rest of `docs/`.
- Policy documented in `AGENTS.md` ("Licensing & Upstream Porting") and `README.md` ("Licensing and upstream contributions"): only port MIT-licensed OSE upstream code, never `premium/`/`enterprise/` code/tests/assets; reimplement edition behaviour from `docs/reimplementation/specs/`; record `Upstream: <sha>`; check `git diff --name-only origin/main..HEAD | grep -E '^(premium|enterprise)/'` is empty before pushing.

### GitHub Pages site (2026-12-23)

- `site/` holds a zero-build static site (landing page plus `features.html`, `install.html`, `mcp.html`, `ci-cd.html`) with self-hosted OFL fonts (Instrument Serif, Instrument Sans, IBM Plex Mono) and screenshots copied from `docs/assets`.
- `.github/workflows/pages.yml` uploads `site/` as the Pages artifact on pushes to `main` that touch `site/`, or on `workflow_dispatch`. Repository Pages source must be set to GitHub Actions.
- The site lives at https://yorch.github.io/baserow/. The reveal animations are gated on a `js` class so the content stays visible without JavaScript.

### Follow-up: remaining upstream security hardening ports (2026-12-23)

PR #2 (merged) shipped the already-ported batch; the remaining conflicted upstream security hand-ports were ported in follow-up PR #5 on `upstream-security-followup` (#6920 was already implemented in the fork's rebuilt `contrib/sso` module on main and only needed verification):

- #6951 revoke a login's access tokens on logout
- #7156 validate the address of AI provider URLs (SSRF)
- #7060 data sync change needs access to the new source/credential
- #7188 stop queued public view exports after password/slug change (migration 0231 in the fork)
- #7203 harden workflow action services returned by published applications
- #7074 harden builder page and dispatch endpoints on published applications
- #7199 MCP requests end quietly when the client hangs up
- #6980 sign-out with an already invalid token doesn't error
- #6920 SSO login with an unknown provider redirects to the sign-in error page (fork `sso` module)
- #7171 realtime connection survives a row opened after a field type change
- frontend `canGenerateAIFieldValues` gating for AI field generate actions

Each port must stay MIT-only per the policy in `AGENTS.md` (only OSE MIT paths; never premium/enterprise code).

### Unofficial fork branding (2026-12-23)

- Public branding is now "Baserow fork (unofficial)" / "unofficial MIT fork of Baserow": the site header badge, titles, descriptions and footer plus the README heading say unofficial fork and carry a "not affiliated with or endorsed by Baserow B.V.; Baserow is a trademark of Baserow B.V." disclaimer.
- Code identifiers stay as they are (`baserow.*` packages, `BASEROW_*` env vars, `ghcr.io/yorch/baserow/*` images) because MIT covers the code but not the name, and renaming internals would be huge churn for no legal gain.

### OpenBaserow name on the site and README (2026-12-23)

- The site and README now brand the fork as **OpenBaserow** (unofficial MIT fork of Baserow): wordmark, titles, descriptions, hero/lede, footer and README heading/intro use OpenBaserow, while keeping "derived from Baserow, created by Baserow B.V." attribution and the trademark/affiliation disclaimer ("OpenBaserow is not affiliated with or endorsed by Baserow B.V. Baserow is a trademark of Baserow B.V.").
- Code identifiers, repo name, packages, env vars and image paths (`ghcr.io/yorch/baserow/*`) are unchanged; the site and README say the repository/images still live under `yorch/baserow`.
- Note: "OpenBaserow" still contains the upstream name, so the disclaimer stays.

### Migrations and E2E green (2026-12-23)

- `integrations.0048_corehttptriggerservice_uid_idx` depended on `0047_http_auth_integration`, a migration the fork never had, so every backend check/test and E2E failed before starting. It now depends on `0046_mcpserverintegration_enabled`.
- The E2E Kuma model stub answers the OpenAI Responses API (`/v1/responses`, streaming and not) because the assistant uses `OpenAIResponsesModel`; its scripted flow follows the fork's MCP tool schemas (`create_database`/`create_tables` without `thought`/`add_sample_rows`, results `created_database`/`created_tables`) and calls `navigate` explicitly. `rows-hold` holds the answer after the tools ran. The e2e stack sets `BASEROW_ASSISTANT_ALLOW_WRITE_TOOLS=true` (write tools are off by default).
- Frontend fixes found through E2E: `useAgentPermissions` merges the single rule a PUT answers instead of replacing them all; assistant navigation waits for the application/resource (realtime broadcast or one fetch) in `openAssistantLocation`; the assistant tab id lives in memory and is only stored on pagehide so a duplicated tab keeps its own; the assistant sidebar item auto-opens on load from the stored state; builder head HTML reads the request event with `useRequestEvent(nuxtApp)`; the HTML element renders its markup client-side through a directive so hydration doesn't insert it twice.
- Test adaptations: `conversationAudience` uses the inline approval rule and people (no teams); the Kuma tests query `/api/assistant/chat/`, and the stop test now holds the answer after the table was created (the rebuilt assistant has no sample-rows sub-agent).

### Restricted view permissions and E2E fixes (2026-12-23)

- A role on a restricted view also applies to the fields of the view's table: `FieldObjectScopeType` resolves `database_view` scopes to `table__view__in`, and `compute_operation_decision` lets a view-scoped role decide `database_field` operations. Without this the permissions object left the grid cells read-only for restricted view editors and pastes skipped those fields.
- `RestrictedViewOwnershipType.can_modify_rows` normalizes row ids to ints because row API views pass the URL `row_id` as a string; otherwise single-row GET/PATCH in the view context were denied and the row modal never kept the `/row/<id>` URL.
- Kanban for restricted view editors checks `database.table.view.move_row` for dragging and keeps the stack context menu (create card) available without `database.table.field.update`; editing/deleting stacks stays gated on `field.update`. The E2E `KanbanPage` uses the fork's `.kanban-view-stack*` classes and opens the create card modal from the stack context menu.
