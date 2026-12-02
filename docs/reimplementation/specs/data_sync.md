# data_sync (enterprise data sync types, periodic sync, two-way sync strategy)

Scope: everything in `enterprise/backend/src/baserow_enterprise/data_sync/`,
`enterprise/backend/src/baserow_enterprise/api/data_sync/`, and
`enterprise/web-frontend/modules/baserow_enterprise/` data-sync pieces. The core data sync
framework (models, handler, job, registries, REST API, PostgreSQL + iCal types) already
lives in MIT core and is NOT part of this rebuild. All features are always enabled; the
original gated every type, the periodic API and the two-way strategy on a workspace
feature flag ("data_sync", plan "Advanced"). In the rebuild: no gating, no
LicenseHandler calls, no LICENSE_UNAVAILABLE deactivation path.

## 1. Summary & user stories
- A workspace member with table-sync permission creates a "synced table" in a database whose
  rows mirror an external source: Jira issues, GitHub issues, GitLab issues, HubSpot
  contacts, or another Baserow table (optionally restricted to a view).
- User picks which source properties become fields (unique-primary property is always on).
  Synced fields are read-only/immutable-typed (except two-way, see below).
- User triggers a sync manually (core endpoint) or configures a periodic interval
  (MANUAL / DAILY / HOURLY + time). A scheduler runs due syncs as a normal sync job on behalf
  of the "authorized user"; repeated failures auto-deactivate the schedule and notify the
  authorized user.
- PostgreSQL data sync (core) is upgraded in enterprise to support two-way sync using the
  "realtime_push" strategy: edits/creates/deletes in the Baserow table are pushed immediately
  (via Celery task, with retries) to the source; failures notify workspace admins and,
  after N consecutive failures, two-way sync is auto-disabled.

## 2. Backend

### 2.1 Core extension points (read these in core, MIT)
- `baserow/contrib/database/data_sync/registries.py`:
  - `DataSyncProperty` (attrs: `unique_primary`, `immutable_properties`, `initially_selected`;
    ctor `(key, name, initially_selected=True)`; methods `to_baserow_field()` returning UNSAVED
    Field model, `get_metadata(baserow_field, existing_metadata)`, `is_equal(baserow_value,
    sync_value)`; some types add `prepare_value(value, metadata)` used by their own get_all_rows).
  - `DataSyncType` (ModelInstanceMixin, CustomFieldsInstanceMixin, ImportExportMixin, Instance):
    attrs `type`, `model_class`, `allowed_fields`, `request_serializer_field_names`,
    `serializer_field_names`, `serializer_field_overrides`, `sensitive_fields`,
    `secret_field_dependencies`, `two_way_sync_strategy_type`; hooks `prepare_values(user, values)`,
    `prepare_sync_job_values(instance)`, `before_sync_table(user, instance)`, `get_properties(instance)`,
    `get_all_rows(instance, progress_builder)`, `create_rows/update_rows/delete_rows` (two-way),
    `get_connection_fields()`, `raise_if_not_connected()`, `export_serialized/import_serialized`.
  - `DataSyncTypeRegistry` -> singleton `data_sync_type_registry` (name "data_sync").
  - `TwoWaySyncStrategy` (hooks `before_enable`, `rows_created`, `rows_updated`, `rows_deleted`) and
    `TwoWaySyncStrategyTypeRegistry` -> singleton `two_way_sync_strategy_type_registry`
    (name "two_way_sync_strategy").
- `data_sync/models.py`: `DataSync` (polymorphic; fields table(1:1), last_sync, last_error,
  auto_add_new_properties, delete_unmatched_rows, two_way_sync, two_way_sync_consecutive_failures),
  `DataSyncSyncedProperty(data_sync, field, key, unique_primary, metadata JSON)`, `SyncDataSyncTableJob`
  (has `triggered_by` = "manual"|"periodic"; constants `DATA_SYNC_JOB_TRIGGERED_BY_PERIODIC`).
- `data_sync/handler.py` `DataSyncHandler` (create/update/sync), `data_sync/job_types.py`
  `SyncDataSyncTableJobType` (type "sync_data_sync_table", max_count 3), `data_sync/operations.py`:
  `SyncTableOperationType` ("database.data_sync.sync_table"), `ListDataSyncJobsOperationType`,
  `ListPropertiesOperationType`, `GetIncludingPublicValuesOperationType` ("database.data_sync.get"),
  `data_sync/exceptions.py` (`SyncError`, `DataSyncDoesNotExist`, ...), `data_sync/utils.py`
  (`compare_date`, `get_data_sync_request_function()`, `get_data_sync_session()` (SSRF-safe via advocate when
  `BASEROW_DATA_SYNC_ALLOW_PRIVATE_ADDRESS` false), `SourceOption`,
  `update_baserow_field_select_options(source_options, baserow_field, existing_mapping) -> mapping`,
  `DATA_SYNC_BLOCKED_URL_ERROR`), `data_sync/data_sync_types.py` (PostgreSQLDataSyncType base, iCal).
- Core REST (already exists) under `/api/database/data-sync/`: `database/{id}/` POST create,
  `{id}/` GET/PATCH, `{id}/sync/async/` POST, `database/{id}/properties/` POST, `{id}/properties/` GET.
  Errors: ERROR_PROPERTY_NOT_FOUND, ERROR_DATA_SYNC_DOES_NOT_EXIST, ERROR_MAX_JOB_COUNT_EXCEEDED,
  ERROR_SYNC_ERROR ("{e}" message), ERROR_UNIQUE_PRIMARY_PROPERTY_NOT_FOUND,
  ERROR_TWO_WAY_DATA_SYNC_NOT_SUPPORTED, ERROR_DATA_SYNC_CREDENTIAL_REQUIRED.
  Request body is driven by the type's `request_serializer_field_names`; response by
  `serializer_field_names` (secrets are write-only: never returned). Changing a field listed as
  dependency in `secret_field_dependencies` requires re-supplying the secret in same PATCH
  (else ERROR_DATA_SYNC_CREDENTIAL_REQUIRED).
- Generic conventions for all types: tokens are in `sensitive_fields` (excluded from workspace export,
  blanked -> "" on import); user-template export blanks all connection fields (`get_connection_fields`).
  `immutable_properties = True` on all enterprise properties (field config not user-editable).
  Dates compared with `compare_date` (minute-level, UTC-normalised). Row dicts returned by
  `get_all_rows` are keyed by property key; rows must be complete listings (the core deletes missing
  ones when `delete_unmatched_rows`).

### 2.2 Domain model (new tables, app `baserow_enterprise`, all extend `DataSync` via multi-table inheritance)
New concrete models (each is a polymorphic child of DataSync; the registry maps `model_class`):
| Model | type id | fields |
|---|---|---|
| LocalBaserowTableDataSync | `local_baserow_table` | source_table FK(Table, null, SET_NULL); source_table_view_id PositiveInteger null (NOT a FK on purpose: deleted view must make sync fail); authorized_user FK(User, null, SET_NULL) |
| JiraIssuesDataSync | `jira_issues` | jira_url URL(2000); jira_project_key Char(255, blank); jira_authentication Char choices API_TOKEN / PERSONAL_ACCESS_TOKEN default API_TOKEN (db_default too); jira_username Char(255, blank); jira_api_token Char(255) |
| GitHubIssuesDataSync | `github_issues` | github_issues_owner Char(255); github_issues_repo Char(255); github_issues_api_token Char(255) |
| GitLabIssuesDataSync | `gitlab_issues` | gitlab_url URL(2000) default "https://gitlab.com"; gitlab_project_id Char(255); gitlab_access_token Char(255) |
| HubSpotContactsDataSync | `hubspot_contacts` | hubspot_access_token Char(255) |
| PeriodicDataSyncInterval | n/a | data_sync OneToOne(DataSync, CASCADE, related_name `periodic_interval`); last_periodic_sync DateTime null; interval Char choices MANUAL/DAILY/HOURLY default MANUAL; when TimeField (UTC); automatically_deactivated bool default False; consecutive_failed_count SmallInt default 0; deactivation_reason Char(20) null choices FAILURE / LICENSE_UNAVAILABLE (keep only FAILURE meaningful; LICENSE_UNAVAILABLE value may be kept in choices for compatibility but never produced); authorized_user FK(User, SET_NULL, null) |
Constants: DATA_SYNC_INTERVAL_MANUAL="MANUAL", _DAILY="DAILY", _HOURLY="HOURLY"; DEACTIVATION_REASON_FAILURE="FAILURE"; JIRA_ISSUES_DATA_SYNC_API_TOKEN="API_TOKEN", JIRA_ISSUES_DATA_SYNC_PERSONAL_ACCESS_TOKEN="PERSONAL_ACCESS_TOKEN".
Migrations: new tables only (all new, so no ZDM concern); `when` has no default (required on create via API; see edge cases). Give non-null new columns on child tables defaults/db_defaults as appropriate (jira_authentication has db_default).

### 2.3 Data sync types (register in `baserow_enterprise.apps` ready(): `data_sync_type_registry.register(...)`)
Common: every type's `get_properties` returns a fixed list in the order below; field `name` = property
display name; ALL are `immutable_properties`. First property is `unique_primary` (non-removable,
read-only). Dates -> Baserow date field with ISO format, include time, 24h, show timezone
(`date_format="ISO", date_include_time=True, date_time_format="24", date_show_tzinfo=True`), compared with
`compare_date`. Text conversion of nested objects: join lists with ", ". Missing -> "" (text) / None (date).
Datetime parsing uses ISO-8601; unparsable -> `SyncError("The date <value> could not be parsed.")`.
HTTP errors: non-OK response with JSON `{"message": ...}` -> SyncError(that message); otherwise
SyncError("The request to GitHub|GitLab did not return an OK response."); network errors ->
SyncError("Error fetching GitHub Issues: <e>") / "Error fetching GitLab Issues: <e>".
Progress: use `ChildProgressBuilder`; one increment per fetched page.
Long-text description/body fields are created with rich text enabled (`long_text_enable_rich_text=True`)
and values passed through core helper `escape_user_file_references` (baserow.contrib.database.fields.rich_text_utils).

#### 2.3.1 `jira_issues`
- allowed/request fields: jira_url, jira_project_key, jira_authentication, jira_username, jira_api_token.
  serializer (response) fields: all except jira_api_token. sensitive: jira_api_token.
  secret_field_dependencies: {jira_api_token: [jira_url]}.
- Upstream: Jira REST via the `atlassian-python-api` `Jira` client with SSRF-safe session
  (`get_data_sync_session()`), timeout 10s, auth: API_TOKEN -> basic (username + token as password);
  PERSONAL_ACCESS_TOKEN -> bearer token. Cloud vs Server/DC auto-detected from `serverInfo`
  (`deploymentType` "Cloud"/"Server"; else version major >= 1000 means Cloud); detection errors ignored (treated Server).
  JQL: with project key: `project=<KEY> ORDER BY created DESC`; without: `created IS NOT EMPTY ORDER BY created DESC`.
  Requests only the Jira issue fields needed by ALL properties' `jira_field` (summary, description, assignee, reporter, labels, created,
  updated, resolutiondate, duedate, status, project); `id` and `key` always returned.
  Page size 100. Cloud: enhanced JQL endpoint with `nextPageToken` paging, total from "approximate issue count" endpoint (progress only). Server: `start/limit` paging using `total`; stop when
  `start >= total` or empty page (server may cap page size below 100; read `maxResults`).
  Progress child_total = ceil(total/page_size) (min 1). Overall get_all_rows progress: 10 units, 9 for fetch.
- Errors (all SyncError): empty first page -> "No issues found. This is usually because the authentication details are wrong."; invalid page response -> "The request to Jira did not return a valid response."; blocked address -> "The provided Jira URL is not allowed because it points to a private address or non-standard port."; HTTPError -> first entry of response JSON `errorMessages`, else str(error); other request error -> "Error connecting to Jira: <e>"; missing id/key -> "The `id` and `key` are not found in the issue. This is likely the result of an invalid response from Jira."
- Property -> field mapping (key | name | Baserow field | source):
  | key | name | field | source |
  | jira_id (unique primary) | Jira Issue ID | text | issue.id |
  | summary | Summary | text | fields.summary |
  | description | Description | long text (rich) | fields.description, Jira wiki markup converted to markdown (library `jira2markdown`) then escaped |
  | assignee | Assignee | text | fields.assignee.displayName |
  | reporter | Reporter | text | fields.reporter.displayName |
  | labels | Labels | text | fields.labels joined ", " |
  | created | Created Date | datetime | fields.created |
  | updated | Updated Date | datetime | fields.updated |
  | resolved | Resolved Date | datetime | fields.resolutiondate |
  | due | Due Date | datetime (with time; value date-only) | fields.duedate |
  | status | State | text | fields.status.name |
  | project | Project | text | fields.project.name |
  | url | Issue URL | URL | `<jira_url>/browse/<issue.key>` |
- Python deps: `atlassian-python-api`, `jira2markdown`.

#### 2.3.2 `github_issues`
- fields: github_issues_owner, github_issues_repo, github_issues_api_token (sensitive, write-only). No secret_field_dependencies.
- Upstream: `GET https://api.github.com/repos/{owner}/{repo}/issues` with headers `Accept: application/vnd.github+json`,
  `Authorization: Bearer <token>`, `X-GitHub-Api-Version: 2022-11-28`; params page (from 1), per_page 50, state=all; timeout 20s; loop until empty page.
  Total pages from `Link` header `rel="last"` (`page=N`), else 1. (Plain `requests`; fixed host, so no SSRF helper needed.)
  Note GitHub's issues endpoint also returns pull requests; the original does not filter them (keep behaviour).
- Mapping: id (unique primary, number, 0 decimals, non-negative) "GitHub Issue ID" <- `number`; title "Title" text <- title; body "Body" rich long text <- body;
  user "User" text <- user.login; assignee "Assignee" text <- assignee.login; assignees "Assignees" text <- logins joined ", "; labels "Labels" text <- label names joined ", ";
  state "State" text <- state; created_at "Created At" datetime; updated_at "Updated At" datetime; closed_at "Closed At" datetime; closed_by "Closed By" text <- closed_by.login;
  milestone "Milestone" text <- milestone.title; url "URL to Issue" URL = `https://github.com/{owner}/{repo}/issues/{number}`.
  Null body: treat as empty string (be defensive; original passes None through escape helper).

#### 2.3.3 `gitlab_issues`
- fields: gitlab_url, gitlab_project_id, gitlab_access_token (sensitive); secret_field_dependencies {gitlab_access_token: [gitlab_url]}.
- Upstream: `GET {gitlab_url}/api/v4/projects/{project_id}/issues`, header `PRIVATE-TOKEN: <token>`, params page/per_page=50/state=all, timeout 20s, via `get_data_sync_request_function()` (SSRF-safe when setting says so). Pages total from `X-TOTAL-PAGES` header else 1. Blocked address -> SyncError("The provided GitLab URL is not allowed because it points to a private address or non-standard port.").
- Mapping: id (unique primary) "Internal unique ID" number; iid "Issue ID" number; project_id "Project ID" number; title "Title" text; description "Description" rich long text; state "State" text;
  created_at/updated_at/closed_at "Created At"/"Updated At"/"Closed At" datetime; closed_by "Closed By" text <- closed_by.name; labels "Labels" text (joined ", ");
  assignees "Assignees" text <- names joined ", "; author "Author" text <- author.name; upvotes "Upvotes" number; downvotes "Downvotes" number (numbers 0 decimals, non-negative);
  due_date "Due date" datetime (date-only value); milestone "Milestone" text <- milestone.title; url "URL to Issue" URL <- web_url.
  Missing numeric values are sent as "" by the original (becomes empty) – treat missing as null.

#### 2.3.4 `hubspot_contacts`
- field: hubspot_access_token (sensitive); response serializer_field_names empty. Base URL `https://api.hubapi.com`, header `Authorization: Bearer <token>`.
- `get_properties`: `GET /crm/v3/properties/contacts?archived=false` (timeout 10). Property list = fixed "Contact ID" (key `id`, number field, unique primary) + one property per returned HubSpot property whose `type` is one of: string, phone_number, number, date, datetime, enumeration (others skipped). Property key = HubSpot property `name`; display name = `label`; field description = HubSpot `description`. `initially_selected` only when `groupName == "contactinformation"` and name does not contain "hs_".
  Errors: SyncError("Error fetching HubSpot properties: <e>").
- Type mapping: HubSpot `type` string -> field: `string` -> text, except `fieldType=="textarea"` -> long text, `fieldType=="phonenumber"` -> phone number; `phone_number` type -> same string handling (field type via fieldType); `number` -> number (compare with Decimal; empty -> None); `date` -> date without time (ISO); `datetime` -> datetime ISO 24h with tz; `enumeration` -> single select. Select options are created from HubSpot `options` (`value` as source id, `label` as text, color "light-blue", order = `displayOrder`) via `update_baserow_field_select_options`; mapping stored in synced property metadata as `select_options_mapping`; row value = mapped option id (unknown/empty -> None). Date values: parse ISO; null -> None.
- Rows: count via `POST /crm/v3/objects/contacts/search` body `{"filterGroups": [], "limit": 0}` -> `total` (for progress, page size 50). Then `GET /crm/v3/objects/contacts` params limit 50, archived=false, properties=<enabled property keys>, cursor via `paging.next.after` until absent. Row `id` = Decimal(contact id). Errors: SyncError("Error fetching HubSpot contacts: <e>"). Only enabled (synced) properties are requested/emitted.
- Only contacts are implemented (no companies/deals types exist in this codebase).

#### 2.3.5 `local_baserow_table`
- allowed_fields: source_table_id, source_table_view_id, authorized_user_id. API request/response: source_table_id (int, required, not null), source_table_view_id (int, optional, nullable). `authorized_user_id` is never accepted from the client: `prepare_values` sets it to the creating/updating user. `get_connection_fields()` -> [] (nothing blanked in user templates).
- `before_sync_table(user, instance)`: if authorized_user is null (deleted user, duplicated table, import), set it to the syncing user and save.
- Source resolution (`SyncError` messages): table not found -> "The source table doesn't exist."; authorized user lacks `ReadDatabaseRowOperationType` on table -> "The authorized user doesn't have access to the table."; source table in a user-template workspace -> "A table of a user template can't be synced."; view id set but not found/accessible (`ViewHandler.get_view_as_user`) -> "The view with id {id} does not exist."
- Properties: "Row ID" (key `id`, number 0 decimals non-negative, unique primary) plus one property per source field with key `field_{id}` and name = field name, only for supported field types; if view set, only fields visible in the view (`view_type.get_visible_field_options_in_order`). Supported source field types: text, long_text, url, email, number, rating, boolean, date, duration, file, phone_number, created_on, last_modified, uuid, autonumber, ai (premium), single_select. Target field = same type copying the type's allowed_fields attributes (name, description-like settings), with overrides: created_on and last_modified -> plain date field, uuid -> text, autonumber -> number. Single select: options are synced via `select_options_mapping` metadata (source option id as string -> target option id), single_select_default remapped; if the field type has no select options nothing is stored. AI field: values prepared through `ai_field_output_registry.get(field.ai_output_type).prepare_data_sync_value(value, field, metadata)` (premium registry `baserow_premium.fields.registries.ai_field_output_registry`). `is_equal`: date vs datetime compared loosely; UUID compared as str.
- Rows: all rows of source table (ordered/filtered by the view's filters and ordering if view set) only enabled property columns; select values mapped through metadata. Progress total 10 (1 setup, 7 query, 2 mapping).
- Import/export (override `import_serialized`): if the source table is in the same import (`id_mapping["database_tables"]`) or config `keeps_unmapped_references`: data sync is re-created with `authorized_user_id=None`, source_table_id remapped, view id remapped via `id_mapping["database_views"]` (if view not mapped and not keeps_unmapped_references -> no data sync created and the table's fields are unlocked), property keys `field_{old}` remapped to `field_{new}` via `id_mapping["database_fields"]` and `select_options_mapping` rewritten using `id_mapping["database_field_select_options"]` (keys remapped from source option ids). Otherwise (e.g. template install, source not copied): no data sync created; table becomes regular editable table (fields `read_only`, `immutable_type`, `immutable_properties` reset to False, table model cache invalidated). If a deferred-callback context is active (`baserow.core.deferred_callbacks`), creation is deferred and wrapped in a transaction; fields re-locked after creation.

#### 2.3.6 PostgreSQL override (two-way)
Enterprise subclass of core `PostgreSQLDataSyncType` (same type id `postgresql`): unregister core one, register subclass; `two_way_sync_strategy_type = "realtime_push"`. Implements:
- `create_rows(serialized_rows, data_sync)`: one batched `INSERT ... VALUES ... RETURNING <unique primary columns>` including only non-unique-primary synced columns (values from `field_{id}` of rows in order of properties); returns for each row `{<unique primary field db_column>: returned value, "id": row id}` so the strategy writes DB-generated primaries back. Empty input -> returns None.
- `update_rows(rows, data_sync, updated_field_ids)`: for each updated field that is a synced property, one `UPDATE schema.table SET col = CASE WHEN (pk cols = ?) THEN ? ... ELSE col END ... WHERE (pk cols) IN (...)`. Rows with empty unique primary values are skipped (row creation may have failed). Missing unique primary property -> SyncError("No unique primary defined. Cannot safely proceed.").
- `delete_rows`: `DELETE ... WHERE (pk cols) IN (...)`, same filtering.
- Identifiers via psycopg `sql.Identifier`, values as parameters, one commit. Errors: `psycopg.OperationalError` -> SyncError("Could not connect to the PostgreSQL database. Please verify the hostname, port, credentials, and SSL mode."); other `psycopg.Error` -> SyncError("A database error occurred while synchronizing. Please verify the table name and column configuration.").
Core-only types (iCal) stay one-way.

### 2.4 Two-way strategy `realtime_push` (class `RealtimePushTwoWaySyncStrategy`, registered into `two_way_sync_strategy_type_registry`)
- Pushes changes to the source immediately by calling the data sync type's `create_rows/update_rows/delete_rows` (core Celery tasks call `rows_created/updated/deleted`; `task_context` is the Celery task for retries).
- Source changes are NOT pulled in realtime; they arrive on the next (manual/periodic) sync. Doc note: conflicts are avoided because source is written immediately; the core sync handler skips rows edited while a fetch was in flight (already in core).
- On `SyncError`: retry with exponential backoff (countdown `2**retries`) until `settings.BASEROW_TWO_WAY_SYNC_MAX_RETRIES` (default 3, core setting); then increment `data_sync.two_way_sync_consecutive_failures`, send `TwoWaySyncUpdateFailedNotificationType` to workspace admins (`baserow.core.notifications.helpers.notify_admins_in_workspace`) with the error string; if consecutive failures >= `settings.BASEROW_TWO_WAY_SYNC_MAX_CONSECUTIVE_FAILURES` (default 8, core setting): under `select_for_update` (re-check `two_way_sync=True`) set `two_way_sync=False`, set all synced fields (with `read_only=False`) to `read_only=True`, send `TwoWaySyncDeactivatedNotificationType` to admins, send `table_updated` signal (`baserow.contrib.database.table.signals.table_updated`, user=None, force_table_refresh=False).
- On success reset `two_way_sync_consecutive_failures` to 0.
- `rows_created`: result list of row dicts to update (e.g., generated primary): drop empty entries and entries containing only `id`; apply with `RowHandler().force_update_rows(user=None, table, rows_values, signal_params={"skip_two_way_sync": True})` inside a transaction.
- `before_enable(...)`: nothing to check in the rebuild (original only checked the feature flag). NOTE signature: strategy `before_enable` is called by core handler; check core call site and match its argument list (original enterprise variant takes `workspace`; core base takes no args) - verify core handler call and keep them consistent.

### 2.5 Periodic sync
- REST (enterprise api urls included at `/api/enterprise/` -> `data-sync/` namespace `baserow_enterprise.api.data_sync`):
  | Method | Path | Body | Response | Errors |
  | GET | `/api/enterprise/data-sync/{data_sync_id}/periodic-interval/` | - | `{interval, when, automatically_deactivated}` | 400 ERROR_USER_NOT_IN_GROUP, 404 ERROR_DATA_SYNC_DOES_NOT_EXIST |
  | PATCH | same | `{interval: "MANUAL"|"DAILY"|"HOURLY", when: "HH:MM:SS" (UTC)}` (`automatically_deactivated` read-only, ignored) | same shape | same |
  - GET: permission `GetIncludingPublicValuesOperationType` on the table; if no interval row exists responds `{"interval":"MANUAL","when":null,"automatically_deactivated":false}`. OpenAPI tag "Database tables", operation ids `get_periodic_data_sync_interval`, `update_periodic_data_sync_interval`.
  - PATCH: atomic; locks DataSync row (`select_for_update(of=("self",))`); executes undo/redo-less action `update_periodic_data_sync_interval` (see below); needs `SyncTableOperationType` on the table. Upsert (`update_or_create`) with interval, when, `authorized_user=request user`, `automatically_deactivated=False` (re-saving re-activates). `consecutive_failed_count` is NOT reset by PATCH in original (consider resetting; harmless).
- Action type `UpdatePeriodicDataSyncIntervalActionType` (type "update_periodic_data_sync_interval", registered in `action_type_registry`; scope = ApplicationActionScope(database id), description "Update periodic data sync interval" / 'Data sync table "%(table_name)s" (%(table_id)s) updated', `DATABASE_ACTION_CONTEXT`). Params: database_id, database_name, table_id, table_name, data_sync_id, interval, when ("%H:%M:%S"). Not undoable (plain `ActionType`, only recorded for history).
- Celery (queue "export"): periodic beat entry added on `app.on_after_finalize` every `BASEROW_ENTERPRISE_PERIODIC_DATA_SYNC_CHECK_INTERVAL_MINUTES` (default 1) calling `call_periodic_data_sync_syncs_that_are_due` (Singleton, raise_on_duplicate False, 5 min soft/hard limit and lock expiry; runs inside `transaction.atomic`). Task `sync_periodic_data_sync(periodic_data_sync_id)` (queue export, no transaction wrapper).
- Due calculation (UTC "now"): not deactivated AND
  - DAILY: `last_periodic_sync` null or before start of today, AND `when` time-of-day <= now time-of-day.
  - HOURLY: `last_periodic_sync` null or before start of the current hour, AND (when.minute, when.second) <= (now.minute, now.second).
  MANUAL never due. Selected rows are locked with `select_for_update(of=(self, data_sync), skip_locked=True)`; for each, `last_periodic_sync = now` is set immediately (bulk_update) and `sync_periodic_data_sync.delay(id)` is dispatched on commit.
- `sync_periodic_data_sync(id)`: loads non-deactivated interval (else skip, return False). Runs `JobHandler().create_and_start_job(authorized_user, "sync_data_sync_table", sync=True, data_sync_id=..., triggered_by="periodic")` so the run appears in sync history. `MaxJobCountExceeded` -> skipped (return False, not a failure). Other exceptions, or a failed job whose human readable error is not the "already running" error (ERROR_SYNC_DATA_SYNC_ALREADY_RUNNING message) -> failed run. In a transaction (row lock): failed -> `consecutive_failed_count += 1`; if >= `BASEROW_ENTERPRISE_MAX_PERIODIC_DATA_SYNC_CONSECUTIVE_ERRORS` (default 4): `automatically_deactivated=True`, `deactivation_reason="FAILURE"`, on commit notify authorized user (`PeriodicDataSyncDeactivatedNotificationType.notify_authorized_user`). Success with count>0 -> reset to 0. If the authorized user is null the job creation fails (counts as failure).
  Note: interval with `authorized_user` deleted cannot sync.
- Env/settings (enterprise settings module): `BASEROW_ENTERPRISE_PERIODIC_DATA_SYNC_CHECK_INTERVAL_MINUTES` (int, default 1), `BASEROW_ENTERPRISE_MAX_PERIODIC_DATA_SYNC_CONSECUTIVE_ERRORS` (int, default 4). Core settings already existing: `BASEROW_DATA_SYNC_ALLOW_PRIVATE_ADDRESS` (default true), `BASEROW_TWO_WAY_SYNC_MAX_CONSECUTIVE_FAILURES` (8), `BASEROW_TWO_WAY_SYNC_MAX_RETRIES` (3).
- Handler: `EnterpriseDataSyncHandler.update_periodic_data_sync_interval(user, data_sync, interval, when)` and `.call_periodic_data_sync_syncs_that_are_due()` / `.sync_periodic_data_sync(id)` as above.

### 2.6 Notifications (register in core `notification_type_registry`)
All with `has_web_frontend_route=True`, `EmailNotificationTypeMixin`.
| type | recipients | data | email title / description |
|---|---|---|---|
| `periodic_data_sync_deactivated` | authorized user of the periodic sync (direct notification, workspace=table's workspace) | data_sync_id, table_name, table_id, database_id, deactivation_reason | "%(name)s periodic data sync has been deactivated." / "The periodic data sync failed more than %(max_failures)s consecutive times and was therefore deactivated." |
| `two_way_sync_update_failed` | all workspace admins | data_sync_id, table_name, table_id, database_id, error | "%(table_name)s two-way sync update failed." / the error text |
| `two_way_sync_deactivated` | all workspace admins | data_sync_id, table_name, table_id, database_id | "%(table_name)s two-way sync deactivated." / "The two-way sync was deactivated because an update failed too many times consecutively. Please manually sync, and reactivate when the problem is resolved." |
(Original also had a LICENSE_UNAVAILABLE variant text; drop.)

### 2.7 Permissions, signals, trash, import/export
- Permissions use core data sync operation types listed above; PATCH needs sync_table operation, GET needs "get including public values". No new operation types.
- No new signals/websocket events (core `table_updated` reused).
- Trash: periodic interval cascades with DataSync (table). LocalBaserowTableDataSync.source_table SET_NULL -> sync then fails with "The source table doesn't exist."
- Export/import: core `DataSyncType.export_serialized/import_serialized` handles tokens (sensitive -> None, blank on import) and properties; the periodic interval is NOT exported/duplicated (a duplicated table has no periodic schedule). Local-table override described in 2.3.5.

## 3. Frontend (`enterprise/web-frontend/modules/baserow_enterprise`)
Core registries (web-frontend/modules/database): `$registry` namespaces `dataSync` (class `DataSyncType` in `database/dataSyncTypes.js`: `getType`, `getIconClass`, `getName`, `getFormComponent`, `isDeactivated(workspaceId)`, `getDeactivatedClickModal`, `getTwoWaySyncStrategy()`), `twoWaySyncStrategy` (`TwoWaySyncStrategyType` in `database/twoWaySyncStrategyTypes.js`: `getDescription`), `configureDataSync` (`ConfigureDataSyncType` in `database/configureDataSyncTypes.js`: `getType`, `name`, `iconClass`, `component`; existing core entries `SyncedFieldsConfigureDataSyncType`, `SettingsConfigureDataSyncType`, `SyncHistoryConfigureDataSyncType`), plus `notification` registry (`NotificationType`).
Registrations (plugin.js): unregister then re-register `PostgreSQLDataSyncType` (enterprise subclass overrides `getTwoWaySyncStrategy()` -> "realtime_push"); register `LocalBaserowTableDataSyncType`, `JiraIssuesDataSyncType`, `GitHubIssuesDataSyncType`, `GitLabIssuesDataSyncType`, `HubspotContactsDataSyncType`; `RealtimePushTwoWaySyncStrategyType` into `twoWaySyncStrategy`; `PeriodicIntervalFieldsConfigureDataSyncType` into `configureDataSync`; notification types; `$registry` paidFeature entry not needed (no gating; drop the DataSync paid feature / modal / deactivation logic: `isDeactivated` returns false everywhere).
Data sync type classes (type id / icon class / name key):
- local_baserow_table / `iconoir-menu` / enterpriseDataSyncType.localBaserowTable "Sync Baserow table"
- jira_issues / `baserow-icon-jira` / .jiraIssues "Sync Jira issues"
- github_issues / `iconoir-github` / .githubIssues "Sync GitHub issues"
- gitlab_issues / `baserow-icon-gitlab` / .gitlabIssues "Sync GitLab issues"
- hubspot_contacts / `baserow-icon-hubspot` / .hubspotContacts "Sync HubSpot contacts"
(Icons `baserow-icon-jira|gitlab|hubspot` are custom icon-font classes; check core icon font / provide SVG equivalents.)
Components (`components/dataSync/`, Composition API preferred; originals are options API using `form` mixin, `useVuelidate`):
- Each form emits submit with `values`, takes props `update` (bool, edit mode) and `disabled`. Secrets: in update mode token starts `undefined` and `FormGroup` "protected-edit" lets the user unlock to enter a new one (sets '' when enabled, undefined when disabled); token required only if not undefined.
- `JiraIssuesDataSyncForm`: jira_url (required, URL), jira_authentication dropdown (API Token = "API_TOKEN" default / Personal access token = "PERSONAL_ACCESS_TOKEN"), jira_username (required only for API_TOKEN, shown only then), jira_api_token (label/helper switch by auth type), jira_project_key (optional).
- `GitHubIssuesDataSyncForm`: github_issues_owner, github_issues_repo, github_issues_api_token (all required).
- `GitLabIssuesDataSyncForm`: gitlab_url (required, URL, default https://gitlab.com), gitlab_project_id, gitlab_access_token (required).
- `HubspotContactsDataSyncForm`: hubspot_access_token (required, protected edit).
- `LocalBaserowTableDataSync` (form): shows "authorizing" presentation with current user's name/avatar; cascading dropdowns Workspace -> Database -> Table (from local stores `workspace/items`, `application/getAll`, only database apps) -> optional View (loaded through core ViewService `fetchAll` when table changes; clearable); values source_table_id (required) and source_table_view_id (nullable). On mount in edit mode it back-fills selected workspace/database from the table id.
- `DataSyncPeriodicIntervalForm`: interval dropdown (Manual/Daily/Hourly); for non-manual: hour (daily only, 0-23), minute (0-59), second (0-59) inputs shown in the browser timezone (timezone label displayed); values converted to UTC `HH:mm:ss` for `when` (via moment); on mount converts stored UTC `when` to local; defaults to current local time. Has a default slot for the save button.
- `ConfigureDataSyncPeriodicInterval` (page registered as configureDataSync "periodic-interval", icon `iconoir-timer`, name "Periodic settings"): loads GET periodic-interval via service, shows alert "Periodic data sync deactivated" with "Activate periodic sync" button when `automatically_deactivated` (activation re-PATCHes the same values), otherwise the form with Save button then "Saved" + Hide. Props database, table.
- Service `services/dataSync.js`: `getPeriodicInterval(dataSyncId)` GET `/data-sync/{id}/periodic-interval/`; `updatePeriodicInterval(dataSyncId, interval, when)` PATCH. NOTE the enterprise client base URL is the enterprise API prefix (client configured at `/api/enterprise/`... verify with how other enterprise services call: original uses `$client` with relative `/data-sync/...`, check whether this resolves to `/api/enterprise/data-sync/` via a dedicated enterprise client or full path `/enterprise/data-sync/`; implementer must confirm in other enterprise services).
- Notifications: `PeriodicDataSyncDeactivatedNotificationType` (type `periodic_data_sync_deactivated`, route to `database-table-open-configure-data-sync` with selectedPage "periodic-interval", via `tableRouteResetViewIfNeeded`), `TwoWayDataSyncUpdateFiledNotificationType` (`two_way_sync_update_failed`, route selectedPage = synced-fields page), `TwoWaySyncDeactivatedNotificationType` (`two_way_sync_deactivated`, same route); content components render the i18n strings below.
- Two-way toggle UI: core settings page offers it when the type's `getTwoWaySyncStrategy()` is set and strategy `getDescription()` text shown.

i18n (English, `locales/en.json`, one-level nested groups):
- enterpriseDataSyncType: localBaserowTable "Sync Baserow table", jiraIssues "Sync Jira issues", githubIssues "Sync GitHub issues", gitlabIssues "Sync GitLab issues", hubspotContacts "Sync HubSpot contacts"
- localBaserowTableDataSync: name "Source table ID", authorizing "You're authorizing your account to select the data from the source table.", workspace "Workspace", database "Database", table "Table", view "View", viewHelper "Only visibile fields and rows matching the filters are synced."
- jiraIssuesDataSync: jiraUrl "Jira instance URL", urlHelper "The base URL of your Jira instance (e.g., https://your-domain.atlassian.net).", authenticationLabel "Authentication", authenticationHelper "Choose how to authenticate with Jira.", projectKey "Jira project key (optional)", projectKeyHelper "The project key of the Jira project (e.g., PROJ). Can be found by clicking on `Project settings` in Jira. If not provided, all the issues will be returned.", jiraUsername "Jira username", usernameHelper "The username of the Jira account used to authenticate. This is the email that you use to sign in.", apiToken "Jira API token", apiTokenHelper "The API token of the Jira account used for authentication. Can be created at https://id.atlassian.com/manage-profile/security/api-tokens.", personalAccessToken "Jira Personal Access Token", personalAccessTokenHelper "The API token of the Jira account used for authentication. Can be created at https://confluence.atlassian.com/enterprise/using-personal-access-tokens-1026032365.html."
- githubIssuesDataSync: owner "Owner", ownerHelper "Username or owner of the repository. Typically in the top left corner `owner / repo`", repo "Repository", repoHelper "The name of the repository. Typically in the top left corner `owner / repo`", apiToken "API token", apiTokenHelper "Can be generated here https://github.com/settings/tokens by clicking on `Generate new token`, select `All repositories`, then under `Repository permissions` set `Issues` to `read-only`."
- gitlabIssuesDataSync: url "Base URL", urlHelper "The base URL of your GitLab instance. (e.g. https://gitlab.com)", projectId "Project ID", projectIdHelper "The ID of the project where you want to sync the issues from. Can be found by going to your project page (e.g. https://gitlab.com/baserow/baserow), click on the three dots in the top right corner, and then on 'Copy project ID: 12345678'.", accessToken "Access token", accessTokenHelper "Can be generated here https://gitlab.com/-/user_settings/personal_access_tokens by clicking on `Add new token`, select `read_api`."
- hubspotContactsDataSync: accessToken "Private app access token", accessTokenHelper "To generate a private app access token in HubSpot, click on Settings in the top bar, navigate to Integrations > Private Apps, and create a new private app. Assign the following scopes: crm.objects.contacts.read, crm.schemas.contacts.read, and crm.objects.custom.read. Finally, click Create app to generate the token."
- configureDataSyncModal: periodicInterval "Periodic settings"
- configureDataSyncPeriodicInterval: title "Periodic settings", saved "Saved", deactivatedTitle "Periodic data sync deactivated", deactivatedText "The periodic data sync was deactivated because it failed to many consecutive times. Please try to sync manually, and if it works as expected, then click on the activate button.", activate "Activate periodic sync" (drop `enterprise`/`more` upsell keys)
- dataSyncPeriodicIntervalForm: intervalLabel "Interval", intervalHelper "How frequently should the the data sync automatically sync.", manual "Manual", daily "Daily", hourly "Hourly", whenHelper "Provide the exact hour, minute, and second when the data sync should sync.", whenHourlyHelper "Provide the exact minute, and second when the data sync should sync.", hour "Hour", minute "Minute", second "Second"
- periodicDataSyncDeactivatedNotification: failure "{name} periodic data sync has been deactivated because it failed too many times consecutively."
- twoWaySyncUpdateFailed: title "{name} two-way sync update failed: {error}"; twoWaySyncDeactivated: title "{name} two-way sync deactivated because an update failed too many times consecutively. Please manually sync, and reactivate when the problem is resolved."
- enterpriseTwoWaySyncStrategyType: realtimePushDescription "Allows editing the cell values directly in Baserow, and pushes it in real-time to the data sync source. Note that the changes are not pulled in real-time because they rely on the (periodic) sync action to complete. It's highly recommended to create backups of the PostgreSQL database to avoid accidental changes."
- Reused core keys: error.requiredField, error.invalidURL, action.save, action.hide.

## 4. MCP/assistant tool surface
Create data sync table (type + config + selected properties), update config / re-supply token, list properties for a type config (core properties endpoint), trigger sync, get sync job status/history, get/set periodic interval (interval, time), re-activate a deactivated periodic sync, enable/disable two-way sync (PostgreSQL), list available data sync types.

## 5. Edge cases, validation, limits
- Tokens never returned by GET; PATCH changing jira_url / gitlab_url without new token -> ERROR_DATA_SYNC_CREDENTIAL_REQUIRED (via core). GitHub owner/repo changes have no dependency declared.
- Periodic `when` required with interval DAILY/HOURLY; for MANUAL the frontend still sends a time; serializer requires `when` (original model `when` non-null) - server should accept when omitted/null for MANUAL (improve) but store a default (00:00:00).
- Hourly uses only minute+second of `when`; daily uses full time of day (UTC).
- Only one sync per data sync concurrently (core lock -> ERROR_MAX_JOB_COUNT_EXCEEDED / sync already running); periodic skips quietly.
- Jira: zero issues is an error (empty project is indistinguishable from bad auth). Jira description non-string (ADF) on Cloud: original assumes string; guard by `str`/empty fallback.
- HubSpot: properties of other types skipped; enabled keys no longer present in HubSpot raise (original StopIteration) - raise SyncError instead.
- Local table: unique primary is source row id; deleted source fields/views handled as above; hidden view fields never exposed; view filters always applied.
- SSRF: Jira and GitLab URLs go through advocate when `BASEROW_DATA_SYNC_ALLOW_PRIVATE_ADDRESS` is false; GitHub/HubSpot hosts are fixed.
- Rate limits/timeouts: 10s (Jira, HubSpot), 20s (GitHub, GitLab) per request.
- Deactivated periodic sync remains stored with interval unchanged except license path; reactivation = PATCH.

## 6. Test checklist
- Each type: get_properties list/order/field types; get_all_rows mapping with mocked HTTP (use `responses`/requests-mock); pagination; error messages above; sensitive fields not serialized; export blanks secrets; user-template export blanks connection fields.
- Jira: cloud vs server detection, JQL with/without project key, auth modes, empty result error, markup -> markdown.
- HubSpot: type mapping incl. textarea/phonenumber/enumeration option sync and removal, initially_selected, cursor paging, only enabled properties requested.
- Local table: permission failure, missing table/view, view filters/hidden fields, select option mapping, AI/uuid/autonumber/created_on overrides, authorized user reset on duplicate/import, import/export remap and fallback to unlocked table, user-template source.
- PostgreSQL two-way: create returns generated primary; update CASE query for multiple rows/fields; delete; empty-primary filtering; error mapping.
- RealtimePush: retries with backoff, failure count, notification, auto-disable & fields read-only, reset on success, rows_created primary write-back with `skip_two_way_sync`.
- Periodic: PATCH/GET (default when absent, permissions, user set as authorized), due selection for DAILY/HOURLY/MANUAL/deactivated, `last_periodic_sync` updated before dispatch, skip_locked, job creation with triggered_by periodic, MaxJobCountExceeded skip, failure counting/deactivation/notification/reset, authorized_user null.
- Notification types: payload, email strings, frontend routes.
- API RBAC for periodic endpoints; action recorded in action history.
- Frontend: each form validation (required, URL, protected token edit), local table cascading dropdowns, periodic form local<->UTC conversion, configure page flows (load, activate, save), notification components.

## 7. Dependencies
- Premium: `baserow_premium.fields.field_types.AIFieldType` and `baserow_premium.fields.registries.ai_field_output_registry` (local table type supports AI source fields). If premium AI is not in core, make that support conditional/registered from premium; core must expose a hook, e.g. `prepare_data_sync_value` on AI output types.
- `baserow_enterprise.features.DATA_SYNC` / `LicenseHandler` / `PaidFeaturesModal` / `DataSyncPaidFeature`: delete all uses.
- Core must already provide: `DataSyncProperty.initially_selected`, `get_connection_fields`, `raise_if_not_connected`, `is_synced_field_read_only`, `skip_two_way_sync` signal param in `RowHandler.force_update_rows`, `ImportExportConfig.keeps_unmapped_references/is_user_template/exclude_sensitive_data`, `register_deferred_callback`, `notify_admins_in_workspace`, `EmailNotificationTypeMixin`, `JobHandler.create_and_start_job` (accepting `triggered_by`). Confirm `TwoWaySyncStrategy.before_enable` signature in core handler vs strategy.
- Third-party: atlassian-python-api, jira2markdown, advocate, requests, celery_singleton.
- Enterprise frontend client base for services: confirm how enterprise services reach `/api/enterprise/`.

## 8. Size & order
Backend (~10 items): models+migration; Jira client+type; GitHub type; GitLab type; HubSpot type; local-table type (largest, incl. import/export); PostgreSQL two-way overrides; realtime-push strategy + notifications; periodic handler/tasks/action/API/settings; registration in apps.py. Frontend (~9 items): 5 type classes + forms (4 simple forms, 1 local-table form), periodic form + configure page + service, strategy type, notification types/components, locales, icons.
Order: models/migration -> registrations skeleton -> GitHub/GitLab (simplest) -> Jira -> HubSpot -> local table -> periodic backend+API -> notifications -> two-way strategy + PostgreSQL -> frontend forms -> periodic UI -> tests.
