# Spec: automatic snapshots, data scanner, date dependency (enterprise -> MIT rebuild)

Licensing note: the original gates all three with enterprise features `automatic_snapshots`,
`data_scanner`, `date_dependency` (workspace-level for snapshots and date dependency,
instance-wide for the scanner). In the rebuild NOTHING is gated: drop every license check,
the "paused_reason = license" state, the 402 `ERROR_FEATURE_NOT_AVAILABLE` responses, the
paid-feature upsell modals/lock icons and the `$hasFeature` checks. Keep one-line feature
constants only if other code still imports them.

All three live in the `baserow_enterprise` Django app (`enterprise/backend/src/baserow_enterprise/`)
and its Nuxt module (`enterprise/web-frontend/modules/baserow_enterprise/`). The implementer
chooses where the MIT code lives; this spec uses logical names.

=====================================================================
# PART A. AUTOMATIC SNAPSHOTS
=====================================================================

## A1. Summary & user stories
- Workspace admin sets ONE workspace-default schedule: every application of the workspace
  (including ones created later) that has no schedule of its own is snapshotted on it.
- Workspace/application admin gives a single application its own schedule, or turns it OFF
  (own schedule with enabled=false opts the app out of the workspace default), or resets it
  to follow the workspace default again (own schedule deleted).
- Admin bulk-applies one schedule to many applications, or bulk-resets them.
- Snapshots are created by the system (no user), flagged automatic, unprotected, and rotated:
  after creation the oldest UNPROTECTED snapshots beyond the application's max snapshots are
  deleted ("retention" = the existing core `max_snapshots` quota; there is no separate
  retention setting).
- Users see in the existing snapshots modal: a schedule section, last run result, and a filter
  All / Automatic / Manual (the filter is already in core `SnapshotsModal.vue`, driven by the
  snapshot field `created_automatically`).
- Workspace admins get an in-app notification when an application's automatic snapshot fails
  with a NEW error.

## A2. Backend
### Core hooks that ALREADY exist in core (read them)
- `baserow.core.snapshots.handler.SnapshotHandler.create_automatic(application, name)`:
  creates a Snapshot with `created_by=None, created_automatically=True, protected=False`;
  raises `ApplicationOperationNotSupported`, `MaxSnapshotsIsZero`, `SnapshotIsBeingCreated`,
  `MaximumSnapshotsReached`, `MaxSnapshotsFullOfProtected`.
- `SnapshotHandler.perform_create(snapshot, Progress)` and `SnapshotHandler.rotate_after_create(application_id)`.
- `baserow.core.snapshots.quota_handler.SnapshotQuotaHandler.get_effective_max_snapshots(application)` (0 = application opted out of snapshots).
- Model `baserow.core.models.Snapshot` has `created_automatically`, `protected`, `mark_for_deletion`.
- `application_type.supports_snapshots`, `application_type.export_safe_transaction_context(application)`.
- Periodic schedule math: `baserow.contrib.integrations.core.utils.calculate_next_periodic_run(interval, minute, hour, day_of_week, day_of_month, from_time, tz)` and constants `PERIODIC_INTERVAL_{MINUTE,HOUR,DAY,WEEK,MONTH}`, `PERIODIC_INTERVAL_CHOICES`, `PERIODIC_TIMEZONE_DEFAULT` in `baserow.contrib.integrations.core.constants`; `baserow.core.datetime.get_timezones`.
- Notifications: `baserow.core.notifications.helpers.notify_admins_in_workspace(workspace, type, data)`, `NotificationType` registry (`notification_type_registry`).
- Permissions: `baserow.core.operations.WorkspaceCoreOperationType`, `ApplicationOperationType`, `ListApplicationsWorkspaceOperationType`; `CoreHandler().check_permissions / filter_queryset / check_multiple_permissions`.
- Actions: `baserow.core.action.registries.ActionType` (`action_type_registry`), `ActionTypeDescription`.
- Celery: `baserow.config.celery.app`, `celery_singleton.Singleton`, `INTEGRATIONS_PERIODIC_TASK_CRONTAB` setting (the per-minute-ish beat cadence).
No new core hook is required for the backend.

### A2.1 Domain model
`AutomaticSnapshotSchedule`
- workspace FK (cascade, related_name `automatic_snapshot_schedules`)
- application FK nullable (cascade). NULL = workspace default.
- enabled bool default True
- interval char(10) in MINUTE/HOUR/DAY/WEEK/MONTH
- timezone char(255) default `PERIODIC_TIMEZONE_DEFAULT` (IANA)
- minute smallint default 0 (minute of hour 0-59; for MINUTE interval = minutes between runs, >=1)
- hour smallint 0-23 default 0; day_of_week 0-6 (0=Monday) default 0; day_of_month 1-31 default 1
- next_run_at datetime null, indexed
- paused_reason char(32) null (original only value "license"; drop in rebuild, or keep column nullable and unused)
- ordering by id.
- Unique: (application) where application not null; (workspace) where application is null.
`AutomaticSnapshotLastRun`: one per application (OneToOne cascade); schedule FK null SET_NULL; finished_at datetime; error text default "" (db_default "").
Migration: two new tables, no change to core tables (core `Snapshot.created_automatically/protected` already exist).

### A2.2 Validation rules (handler)
- timezone must be in `get_timezones()`; hour 0-23; day_of_week 0-6; day_of_month 1-31.
- interval MINUTE: minute >= 1 (it is the number of minutes between runs). Other intervals: minute 0-59.
- Minimum interval: setting `BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_MIN_INTERVAL_MINUTES` (int, default 60, floor 1). Effective interval length: MINUTE -> `minute`; HOUR 60; DAY 1440; WEEK 10080; MONTH 40320 (28 days). Shorter than the min -> `ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INTERVAL_TOO_SHORT` with message [msg: error: minimum interval between automatic snapshots is {min} minutes] On UPDATE the min is only checked if interval or minute changed (so an old schedule can still be turned off / edited after the min was raised).
- Other range errors -> `ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_INVALID` with a human message (e.g. [msg: error: hour must be 0 to 23]).
- Create when one exists (same app, or workspace default) -> `ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_ALREADY_EXISTS` (also on unique-constraint race).
- Create/update recomputes `next_run_at` via `calculate_next_periodic_run`.
- Creating an app schedule for an application type with `supports_snapshots` False -> `ERROR_APPLICATION_OPERATION_NOT_SUPPORTED`.
- Deleting a schedule keeps the snapshots it already created.

### A2.3 Scheduling & execution semantics
- Beat task `check_automatic_snapshots_due` (queue `export`, singleton, 60s limit) is registered at `settings.INTEGRATIONS_PERIODIC_TASK_CRONTAB`. It runs `run_due_schedules(now)` in a transaction.
- `now` is truncated to the minute. Select enabled schedules with `next_run_at <= now` of non-trashed workspaces, ordered by next_run_at,id, `select_for_update(skip_locked)`, batch cap 500 per check (rest picked up next tick). Each schedule handled in its own savepoint; an exception is logged and skipped.
- For each due schedule: set `next_run_at` = next run strictly after now. Guard: if that next run is sooner than `now + min_interval` (schedule created before the min was raised), push it to the first run at/after `now + min_interval` (MINUTE interval: exactly `now + min_interval`). Missed runs are NOT caught up (one run, then next occurrence after now). After commit, enqueue `queue_automatic_snapshots(schedule_id)`.
- `queue_automatic_snapshots`: reload schedule; stop if gone or disabled; compute covered applications; drop those whose effective max snapshots is 0; chain them: enqueue `create_automatic_snapshot(schedule_id, first_app_id, remaining_ids)`.
- Covered applications: app schedule covers just that application; workspace default covers every non-trashed application of the workspace (exclude shared/template apps: use the manager `Application.objects_without_shared`) that has NO schedule row of its own (even a disabled one).
- `create_automatic_snapshot` task: queue = setting `BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_QUEUE_NAME` (default `export`), singleton keyed by `application_id` (a slow snapshot never overlaps), time limit = `BASEROW_JOB_SOFT_TIME_LIMIT` (+60 hard). In a `finally` it always enqueues the next application of the same run (so one failing app can't stop the rest; runs apps sequentially so one run uses one worker).
- Per application (handler): skip silently if schedule gone/disabled, application gone or workspace trashed, or app no longer covered by this schedule (re-check coverage: it may have gotten its own schedule since queueing). Then:
  - name = `Automatic snapshot YYYY-MM-DD HH:MM` in the schedule's timezone; if that name exists for the app, append ` (2)`, ` (3)`...
  - call `create_automatic`. `SnapshotIsBeingCreated` / `MaxSnapshotsIsZero` -> silent skip (no last-run record). `MaximumSnapshotsReached`, `MaxSnapshotsFullOfProtected`, `ApplicationOperationNotSupported`, any other error -> record failure.
  - then `perform_create` inside the application type's `export_safe_transaction_context`; on exception delete the snapshot row and record failure.
  - then `rotate_after_create`; if rotation raises, log, still record SUCCESS (later rotation cleans up).
  - if the new snapshot itself got marked for deletion by rotation (others protected / max lowered meanwhile) record a run with error text: [msg: notice: new snapshot removed immediately because others are protected or the max was lowered]
  - Failure messages stored: max-locks exception -> its own message; room errors -> [msg: error: no room for a new snapshot]; unsupported -> [msg: error: application does not support snapshots]; anything else -> [msg: error: snapshot creation failed] (details only in server log).
- Last-run recording: upsert `AutomaticSnapshotLastRun` (schedule, finished_at=now, error). Send the `automatic_snapshot_failed` notification to workspace admins only when `error` is non-empty AND differs from the previous stored error for that application (a repeating identical failure notifies once; success resets).

### A2.4 REST API (prefix: `/api/enterprise/automatic-snapshots/`, tag "Automatic snapshots"; URL names `application`, `workspace`, `workspace_bulk`)
| Method | Path | operation_id | Body | Response |
|---|---|---|---|---|
| GET | `application/{application_id}/` | get_application_automatic_snapshot_schedule | - | 200 Overview |
| POST | `application/{application_id}/` | create_application_automatic_snapshot_schedule | Create | 200 Schedule |
| PATCH | `application/{application_id}/` | update_application_automatic_snapshot_schedule | Update | 200 Schedule |
| DELETE | `application/{application_id}/` | delete_application_automatic_snapshot_schedule | - | 204 |
| GET | `workspace/{workspace_id}/` | get_workspace_automatic_snapshot_schedules | - | 200 WorkspaceSchedules |
| POST | `workspace/{workspace_id}/` | create_workspace_automatic_snapshot_schedule | Create | 200 Schedule (workspace default) |
| PATCH | `workspace/{workspace_id}/` | update_workspace_automatic_snapshot_schedule | Update | 200 Schedule |
| DELETE | `workspace/{workspace_id}/` | delete_workspace_automatic_snapshot_schedule | - | 204 |
| POST | `workspace/{workspace_id}/bulk/` | bulk_workspace_automatic_snapshot_schedules | Bulk | 204 |
(The enterprise api urls include it as `automatic-snapshots/` under the enterprise API namespace; verify prefix against `baserow_enterprise/api/urls.py` which exists in the repo.)
- Schedule (read): `id, application_id (null for workspace default), enabled, interval, timezone, minute, hour, day_of_week, day_of_month, next_run_at, paused_reason`.
- Create body: `interval` required (enum), other writable fields optional with model defaults: `enabled, interval, timezone, minute, hour, day_of_week, day_of_month`. Update body: all optional.
- Overview (GET application): `{ last_run: {finished_at, error}|null, state: "workspace_default"|"own_schedule"|"off", schedule: Schedule|null, workspace_default: Schedule|null, min_interval_minutes: int }`. state: no own schedule -> workspace_default; own enabled -> own_schedule; own disabled -> off.
- WorkspaceSchedules: `{ workspace_default: Schedule|null, application_schedules: [Schedule], min_interval_minutes }`; application schedules filtered to applications the user can see (ListApplications permission).
- Bulk body: `{application_ids: [int] (1..200), action: "apply"|"reset", schedule?: Create}`. "apply" requires `schedule` (400 validation error on field `schedule`); each selected app gets its OWN copy (fields omitted get model defaults, enabled forced true), creating or updating existing; "reset" deletes own schedules of those that have one. Whole call atomic; every app permission-checked first (any failure -> nothing changes). Unknown/invisible app id -> `ERROR_APPLICATION_DOES_NOT_EXIST`.
- Errors: 400 `ERROR_USER_NOT_IN_GROUP`, `ERROR_REQUEST_BODY_VALIDATION`, `ERROR_APPLICATION_OPERATION_NOT_SUPPORTED`, `ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_ALREADY_EXISTS`, `..._INTERVAL_TOO_SHORT`, `..._INVALID`; 404 `ERROR_APPLICATION_DOES_NOT_EXIST`, `ERROR_GROUP_DOES_NOT_EXIST`, `ERROR_AUTOMATIC_SNAPSHOT_SCHEDULE_DOES_NOT_EXIST` (update/delete of non-existent own/default schedule).
- Exceptions: `AutomaticSnapshotScheduleDoesNotExist/AlreadyExists/IntervalTooShort/Invalid`.

### A2.5 Permissions / operations (register in `operation_type_registry`)
- `workspace.read_automatic_snapshot_schedule`, `workspace.update_automatic_snapshot_schedule` (WorkspaceCoreOperationType)
- `application.read_automatic_snapshot_schedule`, `application.update_automatic_snapshot_schedule` (ApplicationOperationType)
Default roles: these four operations belong to the Admin role (and are listed in the "Added by enterprise" part of the core permission test `backend/tests/baserow/core/test_basic_permissions.py` for admin/member-of-workspace role listings; keep the rebuild consistent with those expected lists, including the non-admin `is_admin: False` case where they still appear). Reading an application's overview needs only the application-level read op so an app admin can see the workspace default that covers them. Workspace read/write ops needed for workspace endpoints.

### A2.6 Actions (undo/redo + action history; all workspace-scoped `cls.scope(workspace.id)`)
`create_workspace_automatic_snapshot_schedule`, `update_workspace_...`, `delete_workspace_...`, `create_application_...`, `update_application_...`, `delete_application_...` (types named `<verb>_{workspace|application}_automatic_snapshot_schedule`). Descriptions e.g. [msg: audit text: schedule deleted for an application (schedule id placeholder)]%(application_name)s" (%(application_id)s)." Params carry ids/names and `original_values` for undo (undo of create = delete; undo of delete = recreate with original values; undo of update = restore original). Update returns original+new values. No trash. Registered in `action_type_registry`. Audit-log entries come from the actions automatically.

### A2.7 Notification
`automatic_snapshot_failed` (NotificationType). Data: `workspace_id, schedule_id, application_id, application_name, error`. Sent to active workspace admins via `notify_admins_in_workspace`. No email.

### A2.8 Settings / env
- `BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_MIN_INTERVAL_MINUTES` (default 60, min 1).
- `BASEROW_ENTERPRISE_AUTOMATIC_SNAPSHOTS_QUEUE_NAME` (default `export`).
Add both to docker-compose env list and docs.
Import/export: schedules are NOT part of application export/import/duplicate. Snapshot restore ignores them.

## A3. Frontend
Core hooks (exist in core `web-frontend/modules/core/plugins.js`, BaserowPlugin):
- `getSnapshotModalComponents(workspace, application)` -> returns array of components rendered inside `SnapshotsModal.vue` (enterprise returns [AutomaticSnapshotScheduleSection]).
- `getWorkspaceSnapshotSettingsComponents(workspace)` -> components in `SnapshotsWorkspaceSettings.vue` (workspace settings page; enterprise returns [AutomaticSnapshotsSettings]).
- `getExtraSnapshotModalComponents` unrelated (RBAC warning).
- Core SnapshotsModal already shows automatic filter (All/Automatic/Manual) from `created_automatically`; strings `snapshotsModal.filterAll/filterAutomatic/filterManual` in core.
Components to build: ScheduleSection (per application; badge "Own schedule"/"Off"/"Workspace schedule", next run, last run status with failure text, buttons Edit schedule / Customise for {name} / Use workspace schedule / Remove schedule / Set up a schedule), ScheduleModal + ScheduleForm (interval select Minutes/Hourly/Daily/Weekly/Monthly; time HH:MM; weekday; day of month; timezone; minute-of-hour for hourly in UTC; only intervals >= min_interval_minutes offered, "every N minutes" only when min < 60; new schedule defaults to DAY at user's current local time to spread load, day_of_week 0, day_of_month 1; 12/24 validation [msg: validation: enter a time such as 02:00]), workspace Settings (workspace schedule card with set up/remove/enable toggle, [msg: label: count of applications following the schedule], searchable table of applications with columns Application / Follows / Schedule / Actions, row actions customise/turn off/turn on/reset, multi-select with "Apply a schedule" bulk modal and "Clear selection"). Notification component for `automatic_snapshot_failed` ([msg: notification: a scheduled snapshot of the named application failed] + [msg: notice: error followed by a pointer to the snapshots modal]) registered in `notificationType` registry; clicking opens the app (routes to application's database/page). Util module: allowed intervals from min, default values, human summaries ([msg: schedule text: singular and plural minute interval pair], [msg: schedule text: every hour at a minute, in UTC], [msg: schedule text: every day at a time], [msg: schedule text: weekly on a weekday at a time], [msg: schedule text: monthly on a day at a time]; [msg: help text: short months use their last day]).
- Fetch via the endpoints above; realtime not used (refetch on open).
- English i18n groups (en.json only): `automaticSnapshots.*` (title "Automatic snapshots", modalTitle [msg: section title: automatic snapshots of an application], badgeOwn "Own schedule", badgeOff "Off", badgeWorkspace "Workspace schedule", off, none, nextRun "Next: {date}", edit "Edit schedule", customise "Customise for {name}", setByWorkspace [msg: label: set by a workspace admin], resetToWorkspace "Use workspace schedule", remove "Remove schedule", setUp [msg: button: set up a schedule], loadFailed, save "Save schedule", repeatLabel "Repeat", repeat* , weekdayLabel "On", dayOfMonthLabel, timeLabel, timeFormatError, everyMinutesLabel [msg: label: minute interval], minutePastLabel [msg: label: minutes past the hour, UTC], timezoneLabel, maxSnapshotsNote [msg: help text: each application keeps up to its max snapshots; applications with max 0 are skipped], everyX summaries, blockedDisabled [msg: status: runs fail because snapshots are off], blockedMaxSnapshotsZero [msg: status: runs skip it because max snapshots is 0], blockedFullOfProtected [msg: status: runs skip it because it is at max and all snapshots are protected], lastRun "Last run: {status}", executionFailed "Failed", executionSucceeded "Succeeded", scheduleBlocked [msg: help text: scheduled snapshots wait until there is room]), `automaticSnapshotsSettings.*` (title, intro, workspaceSchedule "Workspace schedule", workspaceScheduleOff, workspaceScheduleNone, setUpWorkspace [msg: button: set up a workspace schedule], removeWorkspace "Remove workspace schedule", covers [msg: label: count of applications following the schedule, with placeholder], applications "Schedule per application", searchPlaceholder "Search applications", selected "Selected: {count}", applySchedule "Apply a schedule", clearSelection, selectAll, columnApplication/Follows/Schedule/Actions, badgeNotScheduled "Not scheduled", rowActions, noApplications, noSearchResults, customise [msg: toggle label: use a custom schedule], turnOff "Turn off", turnOn "Turn on", bulkTitle [msg: label: schedule for the selected applications]), `automaticSnapshotFailedNotification.{title,description}`.
Remove the paid-feature registration (`paidFeature` "automatic_snapshots") and the `enterpriseBadge`/upsell strings.

## A4. MCP/assistant tools
get/set/delete application schedule; get/set/delete workspace default schedule; bulk apply/reset to a list of application ids; read last run result per application; list snapshots filtered automatic/manual.

## A5. Edge cases
Trashed workspace/app never snapshotted; application with its own disabled schedule is not covered by workspace default; workspace default disabled -> apps without own schedule not snapshotted; MINUTE interval `minute` is a frequency not a clock minute; DAY/WEEK/MONTH follow DST in schedule tz, MINUTE/HOUR computed in UTC; month day 31 -> last day of shorter months (handled by core util); duplicate names; manual snapshot in progress -> skipped silently.

## A6. Test checklist
Validation (each range, tz, min interval incl. update exemption), unique constraints/race, next_run on create/update, due-selection (disabled, trashed workspace, batch cap, no catch-up, min-interval clamp), coverage rules, chained task enqueue even on failure, skip max=0, name uniqueness, failure message mapping, notify only on new error, last-run upsert, rotation failure still success, new snapshot deleted right away message, API perms (admin vs member vs app-admin read), bulk atomicity & apply/reset, action undo/redo, role operation lists, frontend utils, section/settings components, notification component.

## A7. Dependencies / core gaps
None missing in core. Remove license imports (`baserow_premium.license`). Ensure core permission test lists keep the four operations.

=====================================================================
# PART B. DATA SCANNER
=====================================================================

## B1. Summary & stories
Instance staff admins define scans that search every (or selected) workspace's data for sensitive content: a custom pattern (e.g. IBAN shape), a literal list of values, or values taken from a column of a Baserow table. Scans run manually or hourly/daily/weekly; matches are stored as results (table, field, row id, matched value); admins review, resolve (delete) results, export to CSV, and get an in-app + email notification when a run finds new matches. Admin UI at `/admin/data-scanner`.

## B2. Backend
Core hooks existing: `baserow.contrib.database.search.handler.SearchHandler` (`workspace_search_table_exists`, `get_workspace_search_table_model`, `search_config`, `escape_query`), field type `get_search_expression(field, queryset)`, `baserow.core.jobs.registries.JobType` (`job_type_registry`) + `JobHandler().create_and_start_job`, `baserow.contrib.database.export.handler.ExportHandler` helpers and export serializer constants (`SUPPORTED_EXPORT_CHARSETS`, `SUPPORTED_CSV_COLUMN_SEPARATORS`, `DisplayChoiceField`, `ExportedFileURLSerializerMixin`), `APIListingView` (admin crud listing with search/sort/filter), `notification_type_registry` + `EmailNotificationTypeMixin` + `NotificationHandler.create_direct_notification_for_users`, `action_type_registry`/`RootActionScopeType`, Celery `export` queue, `celery_singleton`. Admin API prefix is `/api/admin/` (the rebuild must register an `admin/data-scanner/` include like other admin APIs).
Search tables (per-workspace tsvector tables) are the pre-filter; the scanner depends on workspace search being populated (if a workspace has no search table it is skipped).

### B2.1 Domain model
`DataScan`: name char(255); scan_type in `pattern|list_of_values|list_table`; pattern text null; frequency in `manual|hourly|daily|weekly` default manual; scan_all_workspaces bool default True; workspaces M2M Workspace (used when not all); is_running bool; last_run_started_at, last_run_finished_at datetime null; last_error text null; created_by FK user SET_NULL; created_on auto_now_add; updated_on auto_now; source_table FK Table SET_NULL null; source_field FK Field SET_NULL null; whole_words bool default True (db_default True). ordering -created_on.
`DataScanListItem`: scan FK (cascade, related_name list_items), value text.
`DataScanResult`: scan FK (cascade, related_name results), table FK cascade, field FK cascade, row_id int, matched_value text, first_identified_on datetime indexed, last_identified_on datetime; unique (scan, table, row_id, field); index (scan, first_identified_on); ordering -first_identified_on.
`DataScanResultExportJob(Job)`: export_charset (default utf-8), csv_column_separator (default ","), csv_first_row_header bool default True, filter_scan_id positive int null, exported_file_name text null.
Migrations: 3 new tables + job table; no core-table changes. New fields must keep db defaults (whole_words).

### B2.2 Scannable field types
Source field for `list_table` and fields shown in structure: text, URL, email, number, autonumber, phone number, UUID (set `SCANNABLE_FIELD_TYPES`; content-type model names). Results can match in any field that the search table indexes.

### B2.3 Pattern syntax (must reproduce exactly)
Pattern chars: `A` = any ASCII letter, `D` = digit 0-9, `X` = any single character, `\c` = literal character c (escape; needed for letters A/D/X and punctuation), any other char = literal. Matching is case-insensitive. With `whole_words=True` the match must start/end on word boundaries; else substring. Example: `\N\LDDAAAADDDDDDDDDD` (Dutch IBAN). Pattern max 100 chars. Because the search index tokenizes text and strips punctuation, patterns containing non-alphanumeric literals (`-`, `.`, escaped specials) cannot be tested against the index directly: use a coarse pre-filter on index tokens (e.g. longest alphanumeric fragment) then verify candidates against the real cell text with the full regex. Candidates are always verified against real cell values (using each field type's search-expression text rendering) -- the index is only a pre-filter.

### B2.4 Run semantics (`run_scan`)
- Mark `is_running=true, last_run_started_at=now, last_error=null`.
- Workspaces: all non-trashed, or the selected non-trashed ones.
- list_of_values: values = list items. list_table: distinct non-empty values (stringified) of the source field in the source table; fields of the source table itself are excluded from matches; if the source table/field is gone (SET_NULL) the scan does nothing (and still deletes nothing but stale results of the run -> all results removed).
- Matching for lists: whole_words -> value must appear as complete word(s) (case-insensitive); otherwise case-insensitive substring. Multi-word values are searched as phrases. Query the index in batches of 100 values (OR'ed), then verify.
- Exclude matches in trashed fields, tables, databases and trashed rows.
- Upsert results by unique key (scan, table, row_id, field): new row -> first_identified_on = last_identified_on = run start `now`; existing -> update matched_value and last_identified_on. Upsert in batches of 500. "New results count" = number of rows added (count before/after).
- After all workspaces: delete the scan's results whose `last_identified_on < now` (no longer matching = auto-resolved).
- Any exception -> `last_error` = traceback text; always clears `is_running`, sets `last_run_finished_at`.
- If new results > 0 and no error -> notify all active staff users.
- Celery: `run_data_scan(scan_id)` queue `export`, singleton unique on scan_id, 2h limit. Beat task `check_data_scans_due` every 15 min (queue export, singleton, 15 min limit): (1) any scan `is_running` with `last_run_started_at` older than 2h gets reset: is_running false, last_error [msg: status: scan timed out and was reset]; (2) for non-running scans with frequency != manual, enqueue when never run or `now - last_run_started_at >= interval` (hourly 1h, daily 1d, weekly 7d).
- Update rules: refuse (409) while running. Changing scan_type or the pattern (pattern scans) deletes all results; changing list items deletes results whose matched_value is not in the new list (all if list empty); workspace_ids replaced (cleared if scan_all_workspaces). create sets source table/field only for list_table.
- Delete refused while running; trigger refused while running (409); trigger enqueues async and returns the scan.
- Access: staff only (`IsAdminUser`), no license.

### B2.5 REST API (prefix `/api/admin/data-scanner/`, tag "Admin data scanner")
| Method | Path | operation_id | Notes |
|---|---|---|---|
| GET | `scans/` | admin_data_scanner_list_scans | listing view: `page,size,search` (name), `sorts` over name, scan_type, frequency, created_on (default created_on); includes results_count |
| POST | `scans/` | admin_data_scanner_create_scan | 200 Scan |
| GET | `scans/{scan_id}/` | admin_data_scanner_get_scan | 404 ERROR_DATA_SCAN_DOES_NOT_EXIST |
| PATCH | `scans/{scan_id}/` | admin_data_scanner_update_scan | 404 / 409 ERROR_DATA_SCAN_ALREADY_RUNNING |
| DELETE | `scans/{scan_id}/` | admin_data_scanner_delete_scan | 204; 404/409 |
| POST | `scans/{scan_id}/trigger/` | admin_data_scanner_trigger_scan | 202 Scan; 404/409 |
| GET | `results/` | admin_data_scanner_list_results | listing: search on matched_value, filter `scan_id`, sort first_identified_on / last_identified_on (default -first_identified_on) |
| POST | `results/export/` | admin_data_scanner_export_results | 202 Job; 400 ERROR_MAX_JOB_COUNT_EXCEEDED |
| DELETE | `results/{result_id}/` | admin_data_scanner_delete_result | 204; 404 ERROR_DATA_SCAN_RESULT_DOES_NOT_EXIST |
| GET | `workspace-structure/{workspace_id}/` | admin_data_scanner_workspace_structure | 404 ERROR_GROUP_DOES_NOT_EXIST; databases -> tables -> scannable fields |
Errors: `ERROR_DATA_SCAN_DOES_NOT_EXIST` 404, `ERROR_DATA_SCAN_ALREADY_RUNNING` 409, `ERROR_DATA_SCAN_RESULT_DOES_NOT_EXIST` 404.
Scan JSON: `id,name,scan_type,pattern,frequency,scan_all_workspaces,workspace_ids[],is_running,last_run_started_at,last_run_finished_at,last_error,list_items[str],results_count,source_table_id,source_field_id,whole_words,source_workspace_id,source_database_id,created_on,updated_on`.
Create body: name (req, <=255), scan_type (req), pattern (<=100, req for pattern type), frequency (default manual), scan_all_workspaces (default true), workspace_ids (default []), list_items (default [], req non-empty for list_of_values), source_table_id + source_field_id (both req for list_table), whole_words (default true). Update body: same fields all optional. `source_field_id` must exist and be one of the scannable field types ([msg: error: source field missing] / "...type is not compatible with data scanning."). Required-field validation messages: [msg: error: pattern required for the pattern scan type], [msg: error: list items required for the list-of-values scan type], [msg: error: source table and field required for the list-table scan type].
Result JSON: `id,scan_id,scan_name,workspace_name,database_id,database_name,table_id,table_name,field_name,row_id,matched_value,first_identified_on,last_identified_on` (names null if the related object vanished).
Export job: job type `data_scan_result_export` (max 1 concurrent per user), request fields `csv_column_separator` (choice, default ","), `csv_first_row_header` (default true), `export_charset` (default utf-8), `filter_scan_id` (optional); response adds `created_on, exported_file_name, url`. CSV columns in order: Scan Name, Workspace Name, Database Name, Table Name, Field Name, Row ID, Matched Value, First Identified On, Last Identified On; BOM prefix for utf-8; sorted -first_identified_on; written in pages of 2000 with progress; file name `data_scan_results_<8hex>.csv` in the export storage dir; job cleanup deletes the file. Registered in `job_type_registry`.

### B2.6 Actions
`create_data_scan` ("Data scan "%(scan_name)s" (%(scan_id)s) created"), `update_data_scan`, `delete_data_scan`; root scope, not undoable semantics required (register only for audit/action history). Result delete and trigger have no action.
### B2.7 Notification
`data_scan_new_results` (direct notification to all `is_staff` active users, no workspace, sender none). Data: scan_id, scan_name, new_results_count. Email enabled: title (ngettext) "%(count)d new result found for %(scan_name)s" / "... new results found ...", description 'The data scanner "%(scan_name)s" found %(count)d new match during its latest run. Review the results in the admin panel.' (plural "matches"). Web URL: `admin/data-scanner/results?scan_id=..&scan_name=..`.
### B2.8 Realtime
None. Frontend polls running scans.

## B3. Frontend
Core hooks: admin type registry (`$registry` namespace `admin`, base class used by other enterprise admin types, e.g. `AuditLog`), `job` registry (JobType), `notificationType` registry, `routes.js` extension (Nuxt routes list in module), crudTable (`@baserow/modules/core/crudTable/*`, `baseService`), `jobService`, staff route middleware `staff`.
- Admin type `data-scanner`: sidebar label "Data scanner", route name `admin-data-scanner`, path `/admin/data-scanner` redirecting to `/admin/data-scanner/scans`; children routes `admin-data-scanner-scans` (`scans`) and `admin-data-scanner-results` (`results`); page layout `app`, middleware `staff`, tabs "Scans" / "Results".
- Scans tab: crud table (search, sort) with columns Name, Type (Pattern / List of values / Baserow table), Frequency, Status ("Running since {time}" / "Idle" / "Never run"), Last run, Results (link [msg: plural pair: view the results with a count] -> results tab filtered by scan), row actions menu: Run now, Edit, Delete. "Create data scanner" opens DataScanModal/Form (name, scan type; pattern + help text; list values textarea one per line; source table cascading selects workspace -> database -> table -> field using workspace-structure endpoint, with "No compatible fields" notice; frequency select Manual/Hourly/Daily/Weekly with hourly load warning; [msg: checkbox label: match whole words only] checkbox with help; workspace scope: "Scan all workspaces" toggle else "Add a workspace" repeater). Delete confirm modal ([msg: confirmation: delete the scan and permanently remove all its results] / "Delete scan"). While any scan is running, poll (timer) and refresh the table until idle.
- Results tab: crud table with columns Scan, Workspace, Database, Table, Field, Row ID (link to the row in the app), Matched value, First identified, Resolve action ("Resolve" -> DELETE result, toast "Resolved"); filter by scan ("All scans" / "Filter by scan", "Clear filters"); search; "Export to CSV" opens modal with separator/charset/header options, starts job, polls via job mixin, then offers download (`exportFilename` `data_scan_results_{date}.csv`); failure/cancelled toasts "Export failed"/"Export cancelled".
- Notification component for `data_scan_new_results`: [msg: notification title: new scan result for a named scan] (singular/plural) + [msg: hint: review results in the admin data scanner]; click -> results route with query scan_id.
- Empty states: [msg: empty state: no data scans yet] + description [msg: empty-state text: explains that scans look through the instance or workspaces for patterns and fixed phrases]; "No results found" / [msg: empty state: no scan results yet]
- i18n groups: `adminType.DataScanner` "Data scanner"; `dataScanner.*` (strings as in the original en.json: title, scansTab, resultsTab, createScan "Create data scanner", editScan, column labels, runningSince, idle, neverRun, runNow, edit, delete, nameLabel, namePlaceholder "Enter scan name", scanTypeLabel, patternLabel, patternPlaceholder, patternHelp [msg: help text: pattern alphabet (letter, digit, any-char tokens) and the escape character for literals], listItems*, sourceTableLabel, select*, noCompatibleFields* ([msg: help text: allowed source field types (text, URL, email, number, autonumber, phone, UUID)]), frequency*, hourlyWarning [msg: warning: hourly scans may load the instance heavily], wholeWords*, workspaceScopeLabel "Workspaces to scan", scanAllWorkspaces, filterByScan, allScans, results columns, clearFilters, addWorkspace, scanType*, viewResults, results, noResults, resolveResult, resultResolved, export*), `deleteDataScanModal.*`, `dataScanNewResultsNotification.*`. Drop the paid-feature page guard (still keep staff-only guard: 403 "Forbidden." if not staff).

## B4. MCP tools
CRUD scans, trigger scan, get scan status, list/filter/search results, resolve result, start export + fetch file URL, list workspace structure (scannable fields).

## B5. Edge cases / limits
pattern <=100 chars; list items may be large (batched 100); results unique per cell; scans cannot be edited/deleted/triggered while running; stale-running reset after 2h; deleted source field/table -> SET_NULL, scan silently finds nothing; trashed content excluded; row_id link target gone -> still listed until next run removes it.

## B6. Tests
Pattern->regex conversion incl. escapes; special-char detection and pre-filter fragment choice; whole_words on/off for pattern and lists; list_table excludes source table; trashed field/table/database/row exclusion; upsert dedupe and first/last timestamps; stale result removal; new-results count/notification; cleanup on update (type/pattern/list change); running guards (409); stale reset and due scheduling per frequency; API permissions (non-staff 403), listing search/sort/filter, serializer validation, workspace-structure; export job content/BOM/filter/cleanup; actions registered.

## B7. Dependencies
Needs workspace search tables (core, premium-free). No missing core hooks. Add `admin/data-scanner` include to admin API urls if not present.

=====================================================================
# PART C. DATE DEPENDENCY (field rule + timeline integration)
=====================================================================

## C1. Summary & stories
On a table the user configures one "date dependency": a start-date field, end-date field, duration field and (optionally) a self-referencing link-row field naming each row's predecessors. Then: editing any of start/end/duration derives the others; moving a row reschedules its predecessors/successors so they do not overlap; rows violating the rules are flagged invalid; the timeline view draws dependency arrows between rows and lets users drag-connect rows; the grid shows an icon on involved fields.

## C2. Core field_rules framework (MIT, already in core -- READ IT)
- Model base `baserow.contrib.database.field_rules.models.FieldRule` (table FK related_name `field_rules`, is_active, is_valid, error_text, content_type, polymorphic; `to_dict()`).
- Registry `baserow.contrib.database.field_rules.registries.field_rules_type_registry` of `FieldRuleType` (extends ModelInstanceMixin, CustomFieldsInstanceMixin): overridable members/hooks: `model_class`, `allowed_fields`, `serializer_field_names`, `request_serializer_field_names`, `serializer_field_overrides`, `serializer_mixins`, `request_serializer_mixins`, `enhance_table_queryset`, `enhance_queryset`, `before_row_created(model,row_data,rule,collector)`, `before_row_updated(row,rule,updated_values,collector)`, `validate_row`, `validate_rows`, `can_create_rule`, `prepare_values_for_create/update/import/export`, `before_rule_created/deleted`, `after_rule_created/updated/deleted`, `validate_rule`. Return types `RowRuleChanges(row_id, updated_values, updated_field_ids)`, `RowRuleValidity`, `FieldRuleValidity`.
- `FieldRuleCollector` (`field_rules/collector.py`: add_changes, add_starting_rows, `visited`, processed rows) and `FieldRuleHandler` (`field_rules/handlers.py`: create/update/delete/enable/disable rules, `on_rows_create`, `on_rows_updated`, `validate_row`, `on_table_change`, export/import_rule, invalid rows query, adds the hidden `field_rules_are_valid` boolean column to the user table model when a table has rules - `Table.field_rules_validity_column_added`).
- Receivers: `field_updated/field_deleted` -> `FieldRuleHandler.on_table_change()` (revalidates rules).
- Row hooks already call field rules: `RowHandler.create_rows`, `update_rows` call `FieldRuleHandler.on_rows_create/on_rows_updated/validate_row` and merge cascaded changes (`CascadeUpdatedRows`) into the realtime payload; row API responses include cascade info.
- REST (core): `/api/database/field-rules/{table_id}/` GET list, POST create (body `type`, `is_active`, type fields); `/api/database/field-rules/{table_id}/rule/{rule_id}/` PUT update, DELETE; `/api/database/field-rules/{table_id}/invalid-rows/` GET. Ops: `database.table.field_rules.read_field_rules`, `database.table.field_rules.set_field_rules`. Errors `ERROR_RULE_DOES_NOT_EXIST` 404, `ERROR_RULE_TYPE_DOES_NOT_EXIST` 400, `ERROR_RULE_ALREADY_EXISTS` 409. Realtime messages `field_rule_created/updated/deleted`. Frontend store `database/store/fieldRules.js` (fetchInitial, addRule, updateRule, ruleChanged, delete) with `$bus 'fieldRules/updated'`.
- Application export/import already serialises `field_rules` per table (calls `prepare_values_for_export/import`). Airtable import has an import report for field rules.
So the rebuild only has to supply a registered `FieldRuleType` named `date_dependency`, its model, serializers, calculators and a Celery task. Register in app ready: `field_rules_type_registry.register(DateDependencyFieldRuleType())`; model must be imported in the app's `models.py` and listed in its exports; enterprise `tasks.py` must import the recalc task and route it (task name `date_dependency_recalculate_rows`, queue `export`).
Frontend core hooks: registry namespace `fieldContextItem` (field context menu entries; component props: `table, database, field, fields`, `emits hide-context`), `BaserowPlugin.getGridViewFieldTypeIconsBefore(workspace, view, field)`, `BaserowPlugin.getAdditionalViewContextComponents(workspace, table, view)`, table sidebar context hook (`getAdditionalTableContextComponents` equivalent used for database table context menu in the enterprise plugin returning components list `[..., DateDependencyMenuItem]`), premium registry namespace `timelineFieldRules` with base `TimelineFieldRuleType` (`@baserow_premium/timelineFieldRuleType`, method `getTimelineFieldRuleComponent(rule, view, database)`) consumed by `TimelineGridRowFieldRules.vue`, which renders each active+valid rule's overlay component with props `rows, fields, rule, view, width, height, storePrefix`. Timeline view itself is premium (also being rebuilt as MIT): the overlay needs the timeline's row layout (row positions, start/end field date -> x coordinate scale, row height), and the store `updateRowValue` action under the view store prefix.

## C3. Domain model (`DateDependency(FieldRule)`)
Fields: start_date_field, end_date_field, duration_field, dependency_linkrow_field (FKs to Field, nullable, cascade -> deleting a referenced field deletes the rule, related_name "+"); dependency_linkrow_role (predecessors|successors, default predecessors); dependency_connection_type (end-to-start default | end-to-end | start-to-end | start-to-start); dependency_buffer_type (flexible default in model | fixed | none); dependency_buffer duration default 0; include_weekends bool default true.
At most ONE date-dependency rule per table (checked in `before_rule_created` -> `FieldRuleAlreadyExistsError` -> 409).
Migration: new table `DateDependency` (multi-table inheritance of FieldRule); all new columns nullable or have defaults.
Export: serialise via `to_dict()`; `dependency_buffer` exported as total seconds (number); import maps the four field ids through id_mapping (None stays None) [note: import must also convert seconds back to a duration: be careful, the original does not and relies on the model accepting it -- implement properly].

## C4. API fields (via core field-rules endpoints, `type: "date_dependency"`)
Request/response fields exposed: `is_active` (bool; [msg: help text: when false, the rest of the payload is ignored]), `start_date_field_id`, `end_date_field_id`, `duration_field_id` (ints; required only when `is_active` true), `dependency_linkrow_field_id` (int|null optional); plus base fields (`id,table_id,type,is_valid,error_text`). Advanced attributes (role, connection type, buffer type, buffer, include_weekends) exist in the model but are NOT exposed in the API; on create they take defaults: role predecessors, connection end-to-start, buffer type FIXED (the create path overrides model default flexible with fixed), buffer 0, include_weekends true. (Rebuild may optionally expose them; keep defaults identical when omitted.)
Validation (400 ERROR_REQUEST_BODY_VALIDATION with per-field messages): fields must exist ("Field doesn't exist"), belong to the same table ([msg: error: field belongs to a different table]), be the right type ("Invalid field type"), not read-only ([msg: error: field cannot be read-only]); date fields must NOT include time ([msg: error: date field must not contain a time]); duration field must have format "d h" ([msg: error: duration must follow the "d h" format]); link row must be self-referencing ([msg: error: the link-row field must reference its own table]); start and end field must differ.
Lifecycle: after create / update (if active and valid and all three fields set and the table belongs to a real workspace, not a snapshot) schedule full-table recalculation on commit. `validate_rule` re-validates the rule against current field definitions on every table change and flags `is_valid=false` + `error_text`.

## C5. Row calculation semantics (all in days; DATE fields only)
Definitions: duration = (end - start) + 1 day. Duration must be a positive whole number of days. Row "valid" iff start, end, duration all present, end-start+1d == duration, duration > 0 and whole days.
`before_row_created` / `before_row_updated` (rule active+valid): compare previous values to incoming change set; "NO_VALUE" = field not provided in the payload; explicit null = cleared.
1. Nothing changed -> nothing. Fewer than 2 fields have values in the result, or all 3 changed and all have values -> accept user's values as given (no derivation).
2. Duration set to < 1 day (negative, 0 or hours) -> duration coerced to 0 days and no recalculation.
3. If two or more fields are null -> no recalculation. If start removed while end exists -> duration cleared too.
4. Exactly one field changed: start changed -> if duration present: end = start + duration - 1d; else if end present: duration = end - start + 1d. end changed -> if end < start: shift start so duration is preserved (start = end - (duration-1)); else duration recomputed. duration changed -> if start present: end = start+duration-1; elif end present: start = end-(duration-1).
5. Several fields changed but duration not among them and start+end present -> recompute duration. Start not changed but duration+end present and (duration or end changed) -> recompute start. End not changed, duration+start present and (duration or start changed) -> recompute end.
6. Any type error/overflow -> keep values unchanged (log error).
7. `include_weekends` exists in the model/UI, but the original calculators ALWAYS use calendar days (weekend skipping is NOT implemented). Rebuild: either implement working-day arithmetic (skip Sat/Sun when include_weekends=false for end/start/duration computation, duration then counts only working days) or leave as calendar days and hide the toggle; decide and document. Default behaviour (true) = calendar days.
After deriving, the row's changes (start/end/duration values; updated field ids = those three) are returned as `RowRuleChanges` and merged into the row write, then dependents are rescheduled.
Rescheduling dependents (`DateDependencyCalculator`), only when the rule has a link-row field:
- Build the dependency graph around the changed row using the link-row relation table (`through` table `from_*`/`to_*` columns; link value on a row = its PREDECESSORS: row.to = parent). Walk all ancestors (up to roots) and from roots all descendants, ignoring trashed rows and preventing cycles; one row may have several parents/children and the graph may have several paths. Use one recursive SQL query (PostgreSQL recursive CTE) returning each row with start, end, duration, root, level, path, triggering row, node type ROOT/INTERMEDIATE/LEAF.
- For each leaf path: walk from the changed row toward the root adjusting PREDECESSORS: a parent whose end date is on/after the child's start (or, in flexible-buffer mode, closer than the buffer) is moved earlier so parent.end = child.start - buffer - 1 day, start recomputed from its duration. Walk toward the leaf adjusting SUCCESSORS: a child whose start is on/before parent's end (or closer than buffer) is moved later so child.start = parent.end + buffer + 1 day, end recomputed from its duration. Buffer type `none` -> no rescheduling; `fixed` -> only fix overlaps (child.start <= parent.end) with 1 day gap; `flexible` -> enforce `dependency_buffer` minimum gap.
- Stop walking a path when a row is invalid (predecessors need valid value types; successors need fully valid values), when nothing needed adjusting, or on loops. Rows already `visited` (shared with other rules via the collector, and across a bulk update) are not changed again but still serve as the reference for the next hop.
- Connection types other than end-to-start (end-to-end, start-to-end, start-to-start) exist in the model/UI but the original calculators ONLY implement end-to-start semantics. Same decision as C5.7.
- Changed dependents are returned as additional `RowRuleChanges` (row_id, three values) so realtime updates and cascade info reach clients.
`before_row_created` for a new row also reschedules neighbours (using a temporary row id -1; for a brand new row neighbours are unknown unless link row is part of the payload -- keep behaviour tolerant: only derive the row's own three values).
`validate_row(row)`: store validity per row into the hidden `field_rules_are_valid` column (core handler does that) -> true iff `DateValues.is_valid`. `validate_rows` runs over all rows.

## C6. Full-table recalculation task
Celery `date_dependency_recalculate_rows(rule_id, table_id)` (queue `export`). No-op if rule inactive/invalid. For rows with both start and end set whose duration differs from end-start+1 day (or is null), set duration = that value, only when result > 0 days (implementation: one SQL UPDATE ... FROM). Then mark rows invalid (`field_rules_are_valid = false`) where end-start+1 is null or < 1 day. If table row count > setting `FIELD_RULE_ROWS_LIMIT` (core env, default BATCH_ROWS_SIZE_LIMIT): send a single `table_updated` signal with `force_table_refresh=True`; else emit `rows_updated` for the changed rows (duration field only, with before/after serialized values, `views_before_rows_update`/`serialize_rows_values` before_return values, webhooks+realtime enabled). Finally `SearchHandler.schedule_update_search_data(table, [duration_field])`.
Note: the SQL recalculation only fills duration, never moves start/end.

## C7. Permissions & license
Create/update/delete rules need core op `database.table.field_rules.set_field_rules`; read needs `...read_field_rules`. Original checks workspace feature `date_dependency` in `can_create_rule`, `prepare_values_for_update`, row hooks, validate: remove all (always active).

## C8. Frontend
- Table sidebar context menu, view context menu (via `getAdditionalViewContextComponents`) and field context menu (registry `fieldContextItem`, type `date_dependency`): entry "Configure date dependencies" (icon class `baserow-icon-dependency`). In the field context menu only shown for: date field without time, duration field with format `d h`, link-row field self-referencing. Shown only if user has `database.table.field_rules.set_field_rules`.
- Modal [msg: title: date dependency of a named table]: description [msg: description: declare which rows depend on others; rescheduling shifts dependents]; switch [msg: example title: enable date dependencies for a table named Projects] (only when a rule exists; maps to `is_active`); pickers Start date, End date, Duration (hint: [msg: error: field must use the stated type]d h" format."), Predecessors (optional link-row; hint [msg: help text: use a link-to-table field to connect to predecessors]), each with "Add new field" option that creates a compatible field inline (naming via next available name in sequence; link row created self-referencing named "Parents"). Picker candidates: start/end = date w/o time, not read-only; duration = "d h" duration; link = self-referencing link_row. Vuelidate: start/end/duration required when active. Save -> store `fieldRules` addRule (POST) or updateRule (PUT); errors surfaced with notify. Locale groups `dateDependencyModal.*` (listed in the original en.json; keys include errorTitle, dependencyFieldTooltip "Configure date dependencies", dependencyFieldTooltipError [msg: error: a field rule is faulty], contextMenuItemLabel, title, description, enableDateDependency, start/end/duration labels, durationFieldHint, dependencyLinkrowFieldLabel/Hint, dependencyBufferTypeLabel "Rescheduling logic", durationBufferLabel "Time buffer", dependencyConnectionTypeLabel "Type", advancedSettingsLabel "Advanced settings", includeWeekendsLabel [msg: checkbox label: count weekends in durations], dependencyFieldForReaderTooltip, fieldInvalidTitle, addNewField, linkRowFieldTitle) and `dateDependency.*` invalid-row tooltips ([msg: error: following row invalid], [msg: error: preceding row invalid], [msg: error: a preceding row ends after this row starts], [msg: error: start date missing], [msg: error: end date missing], [msg: error: end date precedes start date], "Duration is empty", [msg: error: duration value invalid], "Duration value mismatch"). Advanced settings UI (buffer type/buffer/connection type/include weekends) is referenced by strings but the API does not expose it; implement only if the backend exposes the attributes.
- Grid view field header icon component (`DateDependencyFieldTypeIcon`) shown before the field type icon for fields used by the rule: tooltip [msg: tooltip: field is part of the date dependency rule] (readers) or "Configure date dependencies" (editors), red when the rule `is_valid` false ([msg: error: a field rule is faulty] + error text); click opens the modal.
- Timeline overlay `DateDependencyConnection` (SVG over timeline rows): for each row with predecessors draws an arrow (rounded-corner path, arrow head 8x5 px, corner radius 10 px, one day = 86400 s scale, handler circles offset 16 px at row corners NE/SE/NW/SW/E/W); invalid connections styled red with tooltip text from the `dateDependency.*` strings (child invalid / parent invalid / predecessor end after successor start); users can drag from a row handle to another row to create a connection (updates the link-row cell via store `updateRowValue`), and click an arrow/handle to remove it. Registered in premium `timelineFieldRules` as type `date_dependency` returning the component only if the user has the read_field_rules permission; rows with start/end changes issue `updateRowValue`, the backend cascades.
- Realtime: store listens to core `field_rule_created/updated/deleted`; rows cascaded come through normal `rows_updated` events.
- Remove paid-feature registration `date_dependency`, lock icon logic, `PaidFeaturesModal` uses.

## C9. MCP tools
get/set/enable/disable the date dependency on a table (field ids), list invalid rows, recalc. Row writes already cascade.

## C10. Edge cases
One rule/table (409 on 2nd); referenced field deleted -> rule cascade-deleted; referenced field type/format changed -> rule marked invalid via `on_table_change`; snapshot/duplicate tables (workspace_id None) skip recalculation; inactive rules ignored; cycles in predecessor graph tolerated (stop on repeat); bulk row updates share a `visited` set so each dependent row changes at most once; duration non-whole-day or <1 day invalid; dates with time not allowed.

## C11. Tests
Calculator matrix: each single-field change, multi-field changes, clearing start/end/duration, negative duration, end before start; dependents: chain, diamond, multiple roots, cycle, flexible vs fixed vs none buffer, invalid neighbour stops walk, visited rows; field validation errors (each message); one-rule-per-table 409; recalc task small/big table paths (rows_updated vs table_updated), invalid flag; validate_rule on field type change; export/import round-trip incl. buffer seconds and id mapping; API create/update with is_active false; frontend modal field filtering, context-menu visibility, timeline path generation/invalid styling.

## C12. Core gaps
No missing core hook for the backend. Timeline view overlay requires `timelineFieldRules` registry (premium frontend, being rebuilt separately) -- coordinate with the timeline-view spec; this spec depends on it. Also depends on `FieldRuleHandler` row hooks (exist).

=====================================================================
# 8. Size & order
- Part A: backend ~8 items (models+migration, handler, service, actions, ops/default-roles, tasks, notification, API views/serializers/errors/settings); frontend ~7 (utils, form, modal, section, workspace settings, notification, i18n). Small-medium; do first (all core hooks present).
- Part B: backend ~8 (models/migration, pattern engine, run/verify/upsert, handler CRUD, tasks, job type + CSV, API incl. listing/export/structure, notification+actions); frontend ~10 (routes/admin type, 2 tabs, form/modal, delete modal, result row link, export modal, service, notification, i18n, scss). Medium-large.
- Part C: backend ~6 (model+migration, serializers/validation, rule type hooks, calculators incl. recursive SQL, recalc task, registration/export-import); frontend ~6 (modal, menu item, field icon, picker, timeline connection SVG overlay + drag, store wiring). Large because of timeline overlay; decide weekend/connection-type scope first.
Suggested order: A -> B -> C (backend) -> C (modal/icon) -> C timeline overlay after timeline view exists.
