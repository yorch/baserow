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
