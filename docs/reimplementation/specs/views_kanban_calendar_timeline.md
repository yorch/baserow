# Spec: Kanban, Calendar (iCal feed + slug rotation) and Timeline views

Scope: view types `kanban`, `calendar`, `timeline` (backend in the premium app, frontend in the
premium web module), plus the Timeline hook that lets table field rules (e.g. date-dependency)
draw overlays on the timeline. Everything is ALWAYS ENABLED in the rebuild. The original gated
the row-listing endpoints, the view types and the decorators behind a "premium" feature check
(with an exemption for template workspaces): there is nothing to gate, drop those checks,
drop the "premium" labels/"deactivated" UI and the "ERROR_FEATURE_NOT_AVAILABLE" cases.

The new code should live in the (relicensed/rewritten) premium package layout, i.e. Django
app `baserow_premium` (or whatever the fork names it) with sub-packages `views`, `api/views/{kanban,calendar,timeline}`
and module `ical_utils`. Frontend: web module `baserow_premium`. Keep table names (below) so
existing databases keep working.

---------------------------------------------------------------------------------------------
## 1. Summary & user stories

- Kanban: a user stacks the rows of a table into columns ("stacks") by the options of one single
  select field (plus an "Uncategorized" stack for empty values). Cards show the fields chosen as
  visible and optionally a cover image from a file field. The user drags cards between/within
  stacks (changes the select value and/or row order), creates cards per stack, edits/creates/deletes
  stacks (which edits the select options of the field), infinitely scrolls each stack.
- Calendar: a user displays rows in a month grid by one date field. Navigate months, create a row
  on a day (+ button prefilled with that day), open/edit/delete rows, search, filter. "+N more"
  expands a day. The view can be shared publicly (normal public-view sharing) and additionally
  exposed as a read-only iCal (.ics) feed that external calendar apps subscribe to; the feed URL
  can be rotated (invalidating old URL) and disabled.
- Timeline: a user sees rows as horizontal bars between a start date field and an end date field
  on a scrollable time axis (hour/day/month units depending on a view "timescale": day, week,
  month, year). Bars can be dragged (move) or resized (start/end edges) to change dates. Rows
  paginate vertically (virtual scroll). Field rules on the table (core) can render overlays
  (e.g. dependency arrows) on top of the bars.
- Common: per-view filters, sorts (kanban/timeline), search (calendar/timeline), decorations
  (row colouring), field visibility/ordering for cards ("field options"), public sharing with
  optional password, duplication/export/import of the view with the table/database, undo/redo of view
  updates, realtime updates, personal/collaborative ownership (generic core).

Out of scope here (separate specs): personal views (ownership types), form survey mode,
row comments, decorator value providers internals, public export of views.

---------------------------------------------------------------------------------------------
## 2. Backend

### 2.1 Core extension points used (all in MIT core, read them)
- `baserow.contrib.database.views.registries.ViewType` and `view_type_registry` (`view_type_registry.register(...)` in
  app `ready()`); generic view CRUD, filters, sorts, decorations, group-bys, field-options endpoints
  already exist in core for any registered ViewType. ViewType class attributes used: `type`,
  `model_class`, `field_options_model_class`, `field_options_serializer_class`, `allowed_fields`,
  `field_options_allowed_fields`, `serializer_field_names`, `serializer_field_overrides`,
  `api_exceptions_map`, `can_decorate`, `can_share`, `has_public_info`; methods overridden:
  `get_api_urls`, `prepare_values`, `before_view_create`, `before_view_update`, `export_serialized`,
  `import_serialized`, `view_created`, `export_prepared_values`, `get_visible_field_options_in_order`,
  `get_hidden_fields`, `enhance_queryset`, `after_field_delete`.
  (Defaults: can_filter=True, can_sort=True, can_aggregate_field=False, can_group_by=False.)
- `baserow.contrib.database.views.models.View` (multi-table inheritance base; slug, public,
  filters, sortings, decorations, ownership, `get_field_options(create_if_missing)`,
  `View.create_new_slug()`); core `ViewHandler`: `get_view_as_user`, `get_view`(supports `pk_field` for
  lookup by another unique column), `get_view_for_update`, `get_public_view_by_slug` (handles password
  / `authorization_token`), `get_public_rows_queryset_and_field_ids`, `get_queryset`, `apply_filters`,
  `apply_ordering`, `rotate_view_slug(user, view, slug_field)`, `update_view_slug(user, view, slug, slug_field)`.
- `baserow.contrib.database.views.registries.view_ownership_type_registry`
  (`enforce_apply_filters(user, view)` must be honoured when listing rows).
- Row listing helpers: `baserow.contrib.database.api.views.utils` (`get_view_filtered_queryset`,
  `get_public_view_filtered_queryset`, `PublicViewFilteredQuerySet`, `get_hidden_field_ids_for_view_user`,
  `paginate_and_serialize_queryset`, `serialize_view_field_options`, `serialize_rows_metadata`,
  `get_public_view_authorization_token`, `parse_limit_linked_items_params`),
  `baserow.contrib.database.views.filters.AdHocFilters` (`from_request`, `only_filter_by_field_ids`,
  `has_any_filters`, `apply_to_queryset`), `views.utils.get_visible_field_ids`,
  `views.utils.check_permissions_with_view_fallback`, `views.signals.view_loaded`,
  `rows.registries.row_metadata_registry`, `api.constants` (ADHOC_FILTERS_API_PARAMS(_NO_COMBINE),
  ADHOC_SORTING_API_PARAM, LIMIT_LINKED_ITEMS_API_PARAM, SEARCH_*_API_PARAM, PAGINATION_API_PARAMS,
  ONLY_COUNT_API_PARAM, ...).
- Field types: `FieldType.can_represent_date(field)` (True for DateField type and for formula fields
  whose formula type is date; False otherwise) decides which fields are valid date fields.
- Action registry: `baserow.core.action.registries.UndoableActionType`, scope
  `ViewActionScopeType`, `VIEW_ACTION_CONTEXT`; `action_type_registry.register`.
- Decorator registries: `decorator_type_registry` (decorator types `left_border_color`,
  `background_color` are registered by premium: both just need `can_decorate=True` views).
- Operation types used by permission checks: `ListRowsDatabaseTableOperationType`,
  `ListViewRowsOperationType` (via `check_permissions_with_view_fallback`), `UpdateViewSlugOperationType`.
- Trash/hierarchy: `baserow.core.mixins.HierarchicalModelMixin` (`get_parent()`).
- Settings in core `config/settings/base.py`: `BASEROW_ICAL_VIEW_MAX_EVENTS` (env, int, default none = unlimited;
  max events per iCal feed), `MAX_NUMBER_CALENDAR_DAYS = 45` (not env), `ROW_PAGE_SIZE_LIMIT`
  (existing), `PUBLIC_BACKEND_URL`, `PUBLIC_WEB_FRONTEND_URL`. Both already in core; docker-compose passes
  `BASEROW_ICAL_VIEW_MAX_EVENTS`.

### 2.2 Domain model (DB tables must keep these names/columns)
All three models inherit `View` (multi-table inheritance, one-to-one parent link).

**KanbanView** (table `database_kanbanview`)
- `single_select_field` FK -> SingleSelectField, null/blank, on_delete SET_NULL, related_name `kanban_view_single_select_field`.
- `card_cover_image_field` FK -> FileField, null/blank, SET_NULL, related_name `kanban_view_card_cover_field`.
- `field_options` M2M(Field) through KanbanViewFieldOptions.

**KanbanViewFieldOptions** (table `database_kanbanviewfieldoptions`): `kanban_view` FK(CASCADE), `field` FK(CASCADE),
`hidden` bool default True, `order` smallint default 32767; Meta: ordering (order, field_id); unique (kanban_view, field).
Default manager hides rows whose view or field is trashed; second manager `objects_and_trash` unfiltered. Implements `get_parent()` -> view.

**CalendarView** (`database_calendarview`)
- `date_field` FK -> Field (any field; validated at API level), null/blank, SET_NULL, related_name `calendar_view_date_field`.
- `ical_public` bool, null=True, default False, db_index.
- `ical_slug` SlugField null=True, unique, default None, db_index.
- Read-only property `ical_feed_url`: None if no slug; else `PUBLIC_BACKEND_URL` + reverse of the feed route
  (`/api/database/views/calendar/<ical_slug>.ics`).
- `field_options` M2M through CalendarViewFieldOptions.

**CalendarViewFieldOptions** (`database_calendarviewfieldoptions`): same shape as kanban (FK `calendar_view`), unique (calendar_view, field).

**TimelineView** (`database_timelineview`)
- `start_date_field` FK Field null/blank SET_NULL related_name `timeline_views_start_date_field`.
- `end_date_field` FK Field null/blank SET_NULL related_name `timeline_views_end_date_field`.
- `timescale` char(32), choices `day|week|month|year`, default `month`, db_default `month`.
- `field_options` M2M through TimelineViewFieldOptions.

**TimelineViewFieldOptions** (`database_timelineviewfieldoptions`): same shape (FK `timeline_view`), unique (timeline_view, field).

Migration needs: to keep existing installs working, preserve these tables exactly (original migrations
0003/0004 kanban, 0008 calendar, 0019 calendar ical, 0020/0021 timeline, plus later unique-constraint
cleanup migrations). For a fresh MIT rewrite creating the tables in an initial migration with the above
shape is fine; any new column on an existing model must have null or db_default (ZDM rule).
Nothing needs to change in core tables.

### 2.3 View type behaviours (register `KanbanViewType`, `CalendarViewType`, `TimelineViewType` into `view_type_registry`)
Common: `field_options_allowed_fields = ["hidden", "order"]`; field-options serializers expose `hidden`, `order`;
`can_decorate = can_share = has_public_info = True`; URLs mounted by `get_api_urls` under the views
URL namespace with prefix `kanban/`, `calendar/`, `timeline/` (final paths `/api/database/views/<type>/...`).
`view_created`: after creation, set field options of the first fields visible: order fields by
(primary field first, then id); Kanban makes first **3** visible (`hidden=False`), Calendar and Timeline first **1**.
`export_prepared_values` (used for duplicate/snapshot style value copying) returns the base values plus the type's field ids.
`enhance_queryset`: prefetch `<type>viewfieldoptions_set` when `prefetch_field_options` (timeline also select_related both date fields).
`get_visible_field_options_in_order(view)`: field options (create if missing) where `hidden=False` OR the field is a
"required" field of the view (kanban: single_select_field & card_cover_image_field; calendar: date_field; timeline: start & end date
fields), ordered by `order`, field id.
`get_hidden_fields(view, field_ids_to_check=None)` -> set of field ids hidden for public/restricted exposure: every table field
(optionally restricted to given ids) that is not one of the required fields and whose field-options row is missing or `hidden=True`.
(This drives which fields public viewers/personal restricted viewers receive; required fields are always exposed.)
`after_field_delete(field)`: kanban resets `card_cover_image_field` (when deleted field is a FileField) / `single_select_field` (SingleSelectField) to null; calendar resets `date_field`;
timeline resets whichever of `start_date_field`/`end_date_field` matched. (Trashing a field must have the same effect: tests assert the reference is removed after trashing.)

**Kanban API fields** (create/update/read view payload): `single_select_field` (int|null, default null), `card_cover_image_field` (int|null).
Validation in `prepare_values`: ids are resolved to field instances; a single select field from another table raises
`KanbanViewFieldDoesNotBelongToSameTable` -> `ERROR_KANBAN_VIEW_FIELD_DOES_NOT_BELONG_TO_SAME_TABLE` (400); a cover image file field
from another table raises core `FieldNotInTable` -> `ERROR_FIELD_NOT_IN_TABLE`. (Field of wrong type cannot be supplied because the
serializer querysets are restricted to SingleSelectField / FileField.)
Export adds `single_select_field_id`, `card_cover_image_field_id` (only when set) and `field_options` list of
`{id, field_id, hidden, order}`. Import remaps field ids through `id_mapping["database_fields"]`, creates field options and records
`id_mapping["database_kanban_view_field_options"][old_id] = new_id`.

**Calendar API fields**: `date_field` (int|null, default null), `ical_public` (bool|null, writable, default null), `ical_feed_url` (string, read-only;
documented as inactive when `ical_public` is false). `ical_slug` is NOT exposed. Validation: date_field must be a field of the same table
(`FieldNotInTable` -> `ERROR_FIELD_NOT_IN_TABLE`) and `can_represent_date` (else `IncompatibleField` -> `ERROR_INCOMPATIBLE_FIELD`).
iCal publicity hooks: `before_view_create`: if `ical_public` truthy, generate a slug. `before_view_update(values, view, user)`: if `ical_public` truthy
and the view has no slug yet, generate one (existing slug is reused on re-enable; disabling keeps the slug but the feed returns 404).
Note: the original wrongly named the second param `table` although core passes the view; implement with the view.
Export adds `date_field_id` (when set) + `field_options`; import maps date_field id tolerant of a missing mapping (-> null) and field options like kanban
(`id_mapping["database_calendar_view_field_options"]`). The iCal slug/`ical_public` are NOT exported (a duplicate/import starts with
no feed; slugs must stay unique).

**Timeline API fields**: `start_date_field`, `end_date_field` (int|null each, default null), `timescale` (choice day|week|month|year).
Validation in `prepare_values`: each provided field must belong to the table (`FieldNotInTable`) and `can_represent_date` (`IncompatibleField`);
if BOTH provided they must be compatible: same `date_include_time`; and when time is included, same `date_force_timezone` (when time is not
included timezone is ignored). Else `TimelineViewHasInvalidDateSettings` -> `ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS` (400).
(Only validated when both are present in the same request; a view may be saved with one date field or none; the frontend validates the pair
when changing only one - keep frontend util in sync.)
`raise_if_invalid_date_settings(view)` (used before listing rows): raises `TimelineViewHasInvalidDateSettings` if either date field is null, `IncompatibleField` if either is no longer a date-capable field, `TimelineViewHasInvalidDateSettings` if the pair is incompatible (rule above).
Export/import: `start_date_field_id`, `end_date_field_id` (when set; import remaps strictly), `timescale` via base values, field options as above (`id_mapping["database_timeline_view_field_options"]`).

### 2.4 Row-fetching logic

**Kanban rows** (`get_rows_grouped_by_single_select_field`): result keyed by select option id as string, plus `"null"` for
rows with empty value; each value `{count, results}`. If the caller passes `select_option` params only those stacks are returned, else all options
of the field + `null`. Per stack `limit/offset` (defaults: limit `min(40, ROW_PAGE_SIZE_LIMIT)`, offset 0) applies to the stack, `count` is the total of rows
in the stack after filters (independent of limit). Ordering inside a stack: the view's sortings if any, else the row `order`/id.
Filtering: if no ad-hoc filters are supplied (or the view ownership type enforces filters) the view filters apply; ad-hoc filters (query params) when present
replace view filters in authenticated list (`ADHOC_FILTERS_API_PARAMS_NO_COMBINE`) and are combined (AND) with view filters in the public endpoint.
Fields the user cannot see (hidden) cannot be filtered or sorted by; view sorts on hidden fields are ignored. Must be done with a bounded number of queries
(one rows query using `id IN (sub-queries per stack)` + one aggregate count query), not one per stack. A single select field without options still returns `null` stack.

**Calendar rows** (`get_rows_grouped_by_date_field`): result keyed by day string `YYYY-MM-DD` -> `{count, results}` for every day in range
[from_timestamp, to_timestamp) that has rows (days without rows may be absent or present with count 0; clients must tolerate both - original returns a defaultdict so only requested buckets with counts appear: every day of the range appears with its count, results may be empty). `limit`/`offset` apply PER DAY.
Day bucketing: if the date field includes time, the bucket timezone is the field's forced timezone if set, else the `user_timezone` query param (default UTC);
from/to are converted to that timezone and split on local midnights (first/last day partial). If the field is date-only, UTC is used, `from` -> its date, `to` -> date + 1 day (so `to_timestamp=2023-01-01` includes rows on Jan 1). Rows with null date never appear.
Within a day: ordered by date field, row `order`, id. `search` + `search_mode` apply (only visible fields searched). Filters like kanban: authenticated endpoint uses ad-hoc filters INSTEAD of view filters when provided (unless ownership forces both); public endpoint always combines view filters AND ad-hoc filters, and ad-hoc filters/`filters` param may only reference publicly visible fields (hidden columns must not be filterable - otherwise counts leak).
Date field that is not date-capable -> `CalendarViewHasNoDateField`.

**Timeline rows**: standard paginated rows listing (same shape as grid/gallery rows lists) built with core helpers; first
`raise_if_invalid_date_settings`; no date-range filtering server side (client fetches pages by scrolling; all rows incl. rows without dates are returned, ordered by the view's sorts/ad-hoc `order_by`).

**iCal feed**: `build_calendar(queryset, view, user_timezone="UTC", limit=None)` returns an iCalendar object: PRODID `Baserow / baserow.io`, VERSION `2.0`,
`X-WR-CALNAME` and `NAME` = view name, `X-WR-TIMEZONE` = event timezone (forced timezone of the date field when it includes time and has one; else the supplied/UTC).
One VEVENT per row with a non-null date field value (rows with null date skipped), limited to `BASEROW_ICAL_VIEW_MAX_EVENTS` if set: UID = frontend row URL
`<PUBLIC_WEB_FRONTEND_URL>/database/{database_id}/table/{table_id}/{view_id}/row/{row_id}` (also used as LOCATION), DTSTART = the date (a DATE value for date-only fields, a tz-aware DATETIME otherwise),
DTSTAMP and LAST-MODIFIED = row `updated_on` (converted to the target timezone), SUMMARY and DESCRIPTION = the human-readable values of the view's visible (non-hidden) card fields, in field-option order, joined with " - " (uses `FieldType.get_human_readable_value`). Hidden fields are never included, the date field is not included unless visible. Missing date field -> `CalendarViewHasNoDateField`. Performance: only fetch the needed columns (defer others).
Rows come from the same queryset as the authenticated view listing with the view's own filters and sorts applied, requested with an anonymous user.

### 2.5 REST API
Prefix `/api/database/views/`. IDs int; slugs `[-\w]+`. Generic view CRUD (`/api/database/views/table/{table_id}/`, `/api/database/views/{view_id}/`, `.../field-options/`, filters, sorts, decorations, `public/info`, rotate-slug etc.) is core and works through the registered types: request `type` values `kanban`, `calendar`, `timeline`.

| Method | Path | Auth | Purpose |
|---|---|---|---|
| GET | `kanban/{view_id}/` | JWT/token (anonymous allowed only if workspace/permissions allow, i.e. AllowAny + permission checks) | Rows grouped by select option |
| GET | `kanban/{slug}/public/rows/` | none (public view; optional password token header) | Public grouped rows |
| GET | `calendar/{view_id}/` | as above | Rows grouped by day |
| GET | `calendar/{slug}/public/rows/` | public | Public rows grouped by day |
| GET | `calendar/{ical_slug}.ics` | none | iCal feed (content-type `text/calendar`, header `Cache-Control: max-age=1800`) |
| POST | `calendar/{view_id}/ical_slug_rotate/` | authenticated | Replace iCal slug; returns the serialized (specific) view |
| GET | `timeline/{view_id}/` | as kanban | Paginated rows |
| GET | `timeline/{slug}/public/rows/` | public | Paginated public rows |

Note routing: the `.ics` route pattern is `(?P<ical_slug>[-\w]+).ics$` registered after the others; keep it from shadowing numeric ids.

Query params:
- Kanban (both): `limit` (default `min(40, ROW_PAGE_SIZE_LIMIT)`), `offset` (default 0), repeatable `select_option=<id|null>[,<limit>[,<offset>]]` (invalid/negative numbers -> `InvalidSelectOptionParameter` 400 `ERROR_INVALID_SELECT_OPTION_PARAMETER`: "The provided select option parameter {name} is invalid. The following structure is expected ?select_option=id,limit,offset (e.g. ?select_option=1,2,3)."; a non-numeric `limit`/`offset` top-level param silently falls back to default; any limit > `ROW_PAGE_SIZE_LIMIT` -> `ERROR_PAGE_SIZE_LIMIT`), ad-hoc filters (`filter__field_<id>__<type>`, `filters` JSON, `filter_type`, ...; see core `ADHOC_FILTERS_API_PARAMS*`), `include=field_options,row_metadata` (authenticated) / `include=field_options` (public), `limit_linked_items`. Public also: `order_by` (ad-hoc ordering replaces the view sorts; unknown or hidden field -> `ERROR_ORDER_BY_FIELD_NOT_FOUND`, not sortable -> `ERROR_ORDER_BY_FIELD_NOT_POSSIBLE`). Authenticated kanban does NOT take `order_by` in the original (view sorts only).
- Calendar (both): required `from_timestamp`, `to_timestamp` (ISO datetimes; from <= to, else 400 validation error; span > `MAX_NUMBER_CALENDAR_DAYS` (45) days -> validation error "the number of days between from_timestamp and to_timestamp must be less than 45 days"), `limit` (default 40, min 1, max 100) and `offset` (default 0, min 0) per day, `user_timezone` (IANA name, invalid -> validation error), authenticated also `search`, `search_mode`, ad-hoc filters (NO_COMBINE), `include`; public: ad-hoc filters (combined), `limit_linked_items`, `include=field_options`.
- Timeline (both): paginated (limit/offset or page/size), `count` (only count -> `{"count": n}`), `include_fields`, `exclude_fields`, `search`, `search_mode`, `order_by`, ad-hoc filters, `include=field_options,row_metadata` (public: field_options only), `limit_linked_items`, `exclude_count`.

Responses:
- Kanban 200: `{"rows": {"<option_id|null>": {"count": int, "results": [row,...]}}, "field_options"?: {...}, "row_metadata"?: {...}}`; rows serialized with the normal row serializer (field ids as `field_<id>`; hidden fields excluded); public returns only publicly visible fields and field_options only for those fields.
- Calendar 200: `{"rows": {"YYYY-MM-DD": {"count": int, "results": [row]}}, "field_options"?, "row_metadata"?}`.
- Timeline 200: standard pagination (`count`, `next`, `previous`, `results`) plus optional `field_options`, `row_metadata`.
- field_options shape (core style): `{"field_options": {"<field_id>": {"hidden": bool, "order": int}}}`, created on demand (`create_if_missing=True` for authenticated; public uses only publicly visible options).
- After successful authenticated listing, send core signal `view_loaded`.
- iCal feed: body = iCalendar text. `Cache-Control: max-age=1800`.

Errors (code, HTTP):
- `ERROR_KANBAN_DOES_NOT_EXIST` 404 "The requested kanban view does not exist." (kanban endpoints and timeline analog `ERROR_TIMELINE_DOES_NOT_EXIST` 404 "The requested timeline view does not exist."; calendar endpoints use the generic `ERROR_VIEW_DOES_NOT_EXIST` 404).
- `ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD` 400 "The requested kanban view does not have a single select option field."
- `ERROR_KANBAN_VIEW_FIELD_DOES_NOT_BELONG_TO_SAME_TABLE` 400 "The provided single select field does not belong to the same table."
- `ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD` 400 "The requested calendar view does not have a date field."
- `ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS` 400 "The requested timeline view does not have valid date settings. Please choose two valid date fields in the table that use the same settings for 'include_time' and use the same timezone for all collaborators."
- `ERROR_INVALID_SELECT_OPTION_PARAMETER` 400 (above), `ERROR_INCOMPATIBLE_FIELD`, `ERROR_FIELD_NOT_IN_TABLE`, `ERROR_USER_NOT_IN_GROUP`, `ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW` 401, `ERROR_CANNOT_SHARE_VIEW_TYPE`, `ERROR_FILTER_FIELD_NOT_FOUND`, `ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST`, `ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD`, `ERROR_FILTERS_PARAM_VALIDATION_ERROR`, `ERROR_ORDER_BY_FIELD_NOT_FOUND`, `ERROR_ORDER_BY_FIELD_NOT_POSSIBLE`, `ERROR_FIELD_DOES_NOT_EXIST`, `ERROR_PAGE_SIZE_LIMIT` (all existing in core).
- (`ERROR_CANNOT_UPDATE_PREMIUM_ATTRIBUTES_ON_TEMPLATE` belongs to the premium-attributes endpoint, not this feature.)
- iCal feed: unknown slug OR `ical_public == false` -> `ERROR_VIEW_DOES_NOT_EXIST` 404; missing date field -> 400 `ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD`. The feed is NOT protected by the public-view password and is independent of the normal `public` flag (`public` and `ical_public` are separate switches; the same view may have either). The feed does not require/accept auth.

Permissions: authenticated listing endpoints call `ViewHandler.get_view_as_user` (checks read-view permission) and then `check_permissions_with_view_fallback(ListRowsDatabaseTableOperationType, ListViewRowsOperationType, user, table, view)`; hidden fields for the requesting user (`get_hidden_field_ids_for_view_user`, relevant for personal/restricted views) are excluded from rows, search, filters and ordering. Rotating slug: requires `UpdateViewSlugOperationType` (checked inside `ViewHandler.update_view_slug`), view type must have `can_share` else `ERROR_CANNOT_SHARE_VIEW_TYPE`. No new operation types are introduced.

### 2.6 Undo/redo & action history
`RotateCalendarIcalSlugActionType` (type `rotate_calendar_ical_view_slug`; description strings: short "Calendar View ICal feed slug URL updated", long "View changed public ICal feed slug URL"; context VIEW_ACTION_CONTEXT). Params: view_id, view_name, table_id, table_name, database_id, database_name, slug (new), original_slug. Scope = view scope (`ViewActionScopeType.value(view_id)`). do(): rotate slug with `slug_field="ical_slug"`, register action with workspace of the view's database, return the view. undo(): set slug back to original; redo(): set to the new slug (both via `update_view_slug(..., slug_field="ical_slug")` on `get_view_for_update(...).specific`). Register in `action_type_registry` at app ready. The rotate endpoint runs in a transaction and returns the specific view serialized with the standard `ViewSerializer`.
Generic view update/create/delete/duplicate/field-options undo is core and applies (tests: undo/redo of kanban and timeline view update; duplicate kanban view with cover image; duplicate calendar view with date field).

### 2.7 Signals / realtime
No new websocket events: core view signals (`view_created/updated/deleted`, `view_field_options_updated`, row events, `field_rule_*`) carry everything; payloads are serialized via the view type's serializers, so calendar's `ical_public`/`ical_feed_url` and kanban/timeline fields appear automatically. After a rotate the core `view_updated` signal fires from `update_view_slug`. `view_loaded` is emitted by list endpoints.

### 2.8 Trash / hierarchy / snapshots
Field-options managers hide records of trashed views/fields. `get_parent()` chain field-options -> view. Duplicating a table/database/application and snapshot restore must go through `export_serialized/import_serialized` above. Personal views of users outside the workspace are skipped by snapshots (core behaviour; test exists for timeline).

### 2.9 Async jobs
None. (Calendar feed is generated synchronously.)

---------------------------------------------------------------------------------------------
## 3. Frontend (Nuxt/Vue 3; web module `baserow_premium`; follow repo rules: composition API for NEW components, no `<style>` blocks, BEM SCSS, English locale only)

### 3.1 Registration (plugin)
- `$registry.register('view', new KanbanViewType(context))`, same for `CalendarViewType`, `TimelineViewType` (class extends core `ViewType` from `@baserow/modules/database/viewTypes`; timeline additionally mixes `BaseBufferedRowViewTypeMixin`).
- Vuex modules (registered under three prefixes so public pages and templates work): `page/view/<type>`, `template/view/<type>` for `kanban`, `calendar`, `timeline` -> getter prefix `${storePrefix}view/<type>/...`. (`page/view/public` getters `getIsPublic`, `getAuthToken` are core.)
- Registry namespace `timelineFieldRules` (new Registry namespace `$registry.registerNamespace('timelineFieldRules')`), instances extend `TimelineFieldRuleType` (Registerable with `getType()` returning a field rule type name and `getTimelineFieldRuleComponent(rule, view, database)` returning a Vue component or undefined).
- View decorators `left_border_color` (place `first_cell`) and `background_color` (place `wrapper`) are registered by the row-colouring feature; they declare compatible view types grid, gallery, kanban, calendar, timeline and are hidden on public views (`page/view/public/getIsPublic`). Kanban cards (core `RowCard`) , calendar cards and timeline bars must consume `decorationsByPlace.first_cell` (left coloured border) and `decorationsByPlace.wrapper` (background colour) using the core `viewDecoration` mixin (`@baserow/modules/database/mixins/viewDecoration`).
- Public routes (page = core `@baserow/modules/database/pages/publicView.vue`): `database-public-kanban-view` `/public/kanban/:slug`, `database-public-calendar-view` `/public/calendar/:slug`, `database-public-timeline-view` `/public/timeline/:slug`.
- Icons classes: `baserow-icon-kanban`, `baserow-icon-calendar`, `baserow-icon-timeline`; color classes: kanban `color-success`, calendar `color-success`, timeline `color-error`. Names (i18n `premium.viewType.*`): "Kanban", "Calendar", "Timeline". Remove "deactivated"/paid-feature modal wiring.

### 3.2 ViewType contract (frontend)
Common: `canFilter()` true; `canSort()` true for kanban & timeline, false for calendar; `canShare()` true; `canShowRowModal()` true; `getPublicRoute()`; `getHeaderComponent()`, `getComponent()`; `getAlwaysVisibleFieldIds(view)` = kanban `[single_select_field, card_cover_image_field]`, calendar `[date_field]`, timeline `[start_date_field, end_date_field]`.
- Kanban `fetch`: if `view.single_select_field` is null reset kanban store (view shows the "stack by" chooser), else dispatch `view/kanban/fetchInitial({kanbanId, singleSelectFieldId, adhocFiltering, adhocSorting})`. `refresh` re-runs fetchInitial (+ optional field options); on `ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD` reset store. `updated(view, oldView)` returns true (=> refresh) when `single_select_field` changed. `fieldOptionsUpdated` -> `forceUpdateAllFieldOptions`. Realtime hooks `rowCreated/rowUpdated/rowDeleted` (only when the table is the current view's table): dispatch `createdNewRow/updatedExistingRow/deletedExistingRow`; `rowUpdated` first waits (bounded timeout) until `getCreating` is false to avoid a create/update race. `afterFieldCreated`: add field to all rows with default value; set field options `{hidden: true, order: maxPossibleOrderValue(32767)}`. `afterFieldUpdated`: if the old field was single select and no longer is, null `single_select_field` and `card_cover_image_field` locally (helper `_setFieldToNull`); `afterFieldDeleted`: null both.
- Calendar: `fetch` -> `view/calendar/resetAndFetchInitial({calendarId, dateFieldId: view.date_field, fields, adhocFiltering})`; `refresh` -> `refreshAndFetchInitial(...)` but skip (return) when the refresh was caused by a `field_updated`/`field_deleted` event for the current date field (handled in `afterFieldUpdated/Deleted`); `updated` returns true when `date_field` changed; row realtime hooks like kanban; `afterFieldUpdated` for the date field: if no longer date-capable null `date_field` and reset store else refetch; `afterFieldDeleted`: null `date_field` and reset. Extra: `getAdditionalCreateShareLinkOptions`/`getAdditionalDisableSharedLinkOptions` -> `[CalendarCreateIcalSharedViewLink]`, `getAdditionalSharingSections` -> `[CalendarSharingIcalSlugSection]`, `getSharedViewText()` = i18n `calendarViewType.sharedViewText`, `isShared(view)` = `!!view.public || !!view.ical_public`, `populate(view)` sets `createShareViewText`. (These are extension hooks of core `ViewType` / the core share-view context; check core names in `web-frontend/modules/database/viewTypes.js` and `components/view/ShareViewLink*`.)
- Timeline: uses core `BaseBufferedRowViewTypeMixin` (store `view/timeline` built from core `store/view/bufferedRows`, service `bufferedRows(client,'timeline')` hitting `/database/views/timeline/{id}/`, `.../public/rows/`, with `count=true` for counts). Override `canFetch(context, database, view, fields)` => both date fields resolve (`getDateField`) and `dateSettinsAreValid`; when it cannot fetch the mixin sets only the view id. `fetchInitial` store action also dispatches `forceUpdateAllFieldOptions(data.field_options)` and requests `includeFieldOptions: true`. Core mixin also loads table field rules (`fieldRules/fetchInitial`) when user has `database.table.field_rules.read_field_rules` and view is not public.
- Timeline utilities (`utils/timeline`): `filterDateFields(registry, fields)`, `getDateField(registry, fields, id)` (field if `canRepresentDate`), `dateSettinsAreValid(start,end)`, `dateFieldsAreCompatible(start,end)` (both have `date_include_time`; equal; and equal `date_force_timezone` only when time is included; MUST mirror the backend rule), `getRowDateValue(registry,row,field)`.

### 3.3 Services (Axios, `$client`)
- Kanban `fetchRows({kanbanId, limit=100, offset, signal, includeFieldOptions, includeRowMetadata=true, selectOptions:[{id,limit?,offset?}], publicUrl, publicAuthToken, orderBy, filters, limitLinkedItems})` -> GET `/database/views/kanban/{id}/` or `.../public/rows/`; `select_option` serialised as `id[,limit[,offset]]`; adds `limit_linked_items` unless "load all"; public token via `addPublicAuthTokenHeader`.
- Calendar `fetchRows({calendarId, limit=100, offset, includeFieldOptions, includeRowMetadata=true, fromTimestamp, toTimestamp (Date/moment, sent as ISO), userTimeZone, publicUrl, publicAuthToken, search, searchMode, filters, limitLinkedItems})` -> GET `/database/views/calendar/{id}/[public/rows/]`; `rotateSlug(viewId)` -> POST `/database/views/calendar/{id}/ical_slug_rotate/`.
- Timeline service = core generic buffered rows service.

### 3.4 Stores
**kanban** (`view/kanban`): state: lastKanbanId, singleSelectFieldId, fieldOptions, stacks `{[optionId|'null']: {count, results, loading}}`, buffer request size (`getBufferRequestSize`, from runtime config, default ~ page size), drag state (dragging row, original stack id, original "before" row), adhocFiltering/adhocSorting, `creating` flag. Actions: `reset`, `fetchInitial` (loads all stacks, drops stale response when view changed), `fetchMore({selectOptionId})` (offset = loaded count, limit = buffer size, one select option), field-option actions (`setFieldOptionsOfField`, `updateAllFieldOptions`, `forceUpdateAllFieldOptions`, `forceDeleteFieldOptions`, `updateFieldOptionsOrder`, `updateFieldOptionsOfField` with optimistic update + rollback + `readOnly` local-only mode), row actions: `createNewRow` (batch create with view id so backend can report hidden rows; row appears only if it matches view filters), `createdNewRow` (insert in right stack at the sorted position; if it would be last in a stack not fully loaded do not insert, only bump count), `deleteExistingRow` (optimistic, rollback on error), `deletedExistingRow` (decrement count, remove card; if row not loaded use `canTellIfDeletedRowWasCounted` + filter matching), `updatedExistingRow` (compute old/new membership by filters, stack and sort position; move/insert/remove card and adjust counts), `updateRowValue`, `refreshRowFromBackend`, `rowMatchesFilters`, drag actions `startRowDrag`, `stopRowDrag`, `cancelRowDrag`, `forceMoveRowTo`, `forceMoveRowBefore`, stack actions `createStack({fields,color,value})` (appends a select option via field update API), `updateStack`, `deleteStack` (removing option), `addField`, `updateRowMetadata`. Drag semantics: dropping a card in another stack = batch-update row with new select option value (undo/redo action group id shared with the move); then if the "before row" changed (or stack changed) and the view has NO sortings, call row *move* endpoint (`before_id` = next card or null) with the view id; with sortings active skip the move call (position determined by sort) and if the card landed last in a not-fully-loaded stack remove it optimistically until next page load. If the backend reports the row hidden by filters after update, remove it and show the "row hidden" notification (core `reportHiddenRows`). Errors roll back the card to original stack/position.
**calendar** (`view/calendar`): state: lastCalendarId, dateFieldId, fieldOptions, dateStacks `{ 'YYYY-MM-DD': {count, results, loading} }`, bufferRequestSize (10 rows per day initially), selectedDate (moment), activeSearchTerm, hideRowsNotMatchingSearch, adhocFiltering, loadingRows, creating. Actions: `reset`, `resetAndFetchInitial`, `refreshAndFetchInitial`, `fetchInitial` (on SSR only fetch if the field has a forced timezone or is date-only; otherwise wait for the client since user timezone is unknown), `fetchMonthly({dateTime, fields, includeFieldOptions})` (range = whole visible month grid via `getMonthlyTimestamps` incl. leading/trailing days; sends `user_timezone`; ignores out-of-order responses; on `ERROR_CALENDAR_VIEW_HAS_NO_DATE_FIELD` resets), `fetchMore({date, fields})` (range = that day, offset = loaded), field options actions as kanban, row create/update/delete actions mirroring kanban but keyed by day (compute the day of a row's date value in the calendar timezone), `updateSearch`, `updateSearchMatchesForRow`, `selectDateAndStartLoading`, `selectRow`, `refreshRowFromBackend`. Getters: `getTimeZone(fields)` = date-field forced timezone if date includes time and forces one, `UTC` for date-only, else browser user timezone; `getDateField`, `getSelectedDate`, `getAllRows`, `getDateStack`, `getCalendarTimezoneAndDateLoaded`, `getDateFieldIdIfNotTrashed`, `getServerSearchTerm` (search term sent to the server only when hiding non-matching rows is on; the calendar header search always hides non-matching rows).
**timeline** (`view/timeline`): thin wrapper over core buffered rows store; `populateRow` sets `row._.metadata`.

### 3.5 Components and flows (user-visible strings in 3.7)
Kanban: `KanbanView` (if no single select field -> full-page `KanbanViewStackedBy` chooser `ChooseSingleSelectField` core component; otherwise horizontal stacks: Uncategorized stack first, then one `KanbanViewStack` per select option in the field's option order, then "Add stack" button (visible to users with `database.table.field.update`, not read-only, field not `immutable_properties`)). `KanbanViewStack`: header (option chip with its colour, or "Uncategorized"; row count; context menu), infinite-scroll list (virtual buffer) of core `RowCard` components (fields = visible card fields, cover = `card_cover_image_field`, decorations), "+" footer button creating a card with the stack's select value preselected (permission `database.table.create_row` or `database.table.view.create_row`), drag & drop of cards with edge auto-scroll, retry link on load errors. `KanbanViewStackContext`: "Create card", "Edit stack", "Delete stack" (delete asks confirmation; deletes the select option; warns about data loss). `KanbanViewCreateStackContext`/`UpdateStackContext`/`OptionForm`: colour picker + name. `KanbanViewHeader`: "Stack by"/"Stacked by {fieldName}" dropdown (editable only with `database.table.view.update`) and "Customize cards" -> core `ViewFieldsContext` (hide/show/reorder fields + cover image field chooser, permission `database.table.view.update_field_options`). Row create/edit via core `RowCreateModal`/`RowEditModal` (with navigation) and card context menu (delete).
Calendar: `CalendarView` -> `CalendarMonth` (header with `ViewDateIndicator` (month label) + `ViewDateSelector` (prev/next/today, unit month); weekday header (locale first day); a 6-week grid of `CalendarMonthDay` cells (days outside current month dimmed, today/weekend classes), month changes debounced 400 ms, loading overlay); `CalendarMonthDay` shows `CalendarCard`s (card label = visible fields; decorations), a "+" create button (needs create-row permission and not read-only; prefilled date value = that day (ISO datetime if field includes time, `YYYY-MM-DD` otherwise; skipped if the date field is not writable, e.g. formula)), "N more..." link opening `CalendarMonthDayExpanded` popup (own infinite scroll via `fetchMore`, "try again" on error). Row edit/create modals, card context menu (delete row). `CalendarViewHeader`: "Display by"/"Displayed by “{fieldName}” field" (opens `SelectDateFieldModal` using `DateFieldSelectForm`; only date-capable fields; empty-state "There are no date fields in this table, please create one first."), "Labels" (ViewFieldsContext, no cover image), search box (`ViewSearch`, always hide non-matching rows). Sharing UI: in the share-view popup add the "Sync to an external calendar" button (`CalendarCreateIcalSharedViewLink`: toggles `ical_public` via `view/update` with `refreshFromFetch: true`; label flips to "Disable external sync") and `CalendarSharingIcalSlugSection` (when `ical_public`: title "Sync to an external calendar", description "Paste this link into your calendar application", read-only box with `ical_feed_url`, copy button (tooltip `shareViewLink.copyURL`) and, when editable, a "generate new URL" button opening the core `ViewRotateSlugModal` with a service exposing `rotateSlug(viewId)`).
Timeline: `TimelineView`: if date settings invalid and the user can change them -> `TimelineDateSettingsInitBox` (form with start/end field dropdowns + Save), otherwise `TimelineContainer`. `TimelineContainer`: header (`ViewDateIndicator`, `ViewDateSelector` with unit = timescale, timescale dropdown button listing day/week/month/year; selecting calls `view/update {timescale}` if user can update the view (`database.table.view.update`) else local `view/forceUpdate`), grid header (column labels), virtually-scrolled grid body, floating "+" create button (create-row permission; opens `RowCreateModal`), `RowEditModal`. Timescale settings: day = 24 visible columns of 1 hour (header format `HH`, 1-hour step, alternate shading every 12h), week = 7 day columns, month = 31 day columns, year = 12 month columns (step still 1 day). Visible-column count fits the viewport; min column width 32 px; row height 33 px; available range per scale (first/last date) e.g. day: 4 years back .. 10 years forward, week: 30 back .. 70 forward, month: 100 back .. 500 forward, year: 130 back .. 1500 forward, expanded on demand when scrolling to an out-of-range date. The grid opens scrolled to the start of the current timescale unit "today" (a "now" cursor line is drawn). Row bars (`TimelineGridRow`): positioned by start/end dates in the start field timezone (forced timezone or UTC); date-only fields include the whole end day (end + 1 day); minimum bar width half a column; label = visible field values joined with " - "; hover shows resize handles at both ends (hidden when the date field is read-only or bar too tiny); dragging the bar (after a small movement threshold) moves both dates by the number of "steps" (day, hour for day scale), resize handle changes start or end; the drag emits `updating-row` (enables horizontal auto-scroll) and `update-row {startOffset, endOffset}`; click without drag opens the row modal. Writes through store action `updateRowValues` (optimistic, both fields in one request, formatted by the date field type). Invalid rows (missing dates, end before start, or outside available range) are shown as an expand button ("TimelineGridShowRowButton") that opens the row modal; rows whose start/end is off-screen show "go to start"/"go to end" buttons that scroll to the date (with date label tooltip). Read-only if the view is read only, public, or the user lacks `database.table.update_row` / `database.table.view.update_row`, or the individual date field is not writable. `TimelineViewHeader`: "Date settings" (context with `TimelineDateSettingsForm`: start & end dropdowns excluding each other's selection, incompatibility error banner), "Labels" (ViewFieldsContext, no cover), search. Dev-only debug badge optional (skip).
Field-rule integration: `TimelineGridRowFieldRules` is mounted inside `TimelineGrid` after the rows and, for each active AND valid field rule of the current table in the core `fieldRules` store (`fieldRules/getRules({tableId})`), looks up `$registry.get('timelineFieldRules', rule.type)`; unknown type -> ignored; asks the registered `TimelineFieldRuleType.getTimelineFieldRuleComponent(rule, view, database)` and, if a component is returned, renders it with props `rows` (the rows buffer entries that currently hold a row: `[{item: row, position:{top}}, ...]`), `fields`, `rule`, `view`, `width` (grid pixel width), `height` (grid pixel height), `store-prefix`. The timeline grid `provide`s `getRowPosition(rowBufferItem)` => `{left, top, width, height}` in grid pixel coordinates of the bar (left = left padding(2px) + date offset). The overlay is an absolutely positioned SVG layer above the grid. The enterprise date-dependency feature registers `DateDependencyTimelineComponent` for rule type `date_dependency` (only when the user has `database.table.field_rules.read_field_rules`); the timeline must therefore (a) keep the registry namespace `timelineFieldRules`, (b) keep those props and the injected `getRowPosition`, (c) refresh rules in realtime through core `fieldRules` store events `field_rule_added/updated/deleted`. An unused placeholder `TimelineGridRowDependencies.vue` exists in the original; do not recreate it.

### 3.6 Realtime (frontend)
Core realtime already routes row/field/view events to the ViewType hooks (`rowCreated`, `rowUpdated`, `rowDeleted`, `afterFieldCreated/Updated/Deleted`, `refresh`, `fieldOptionsUpdated`, `updated`). Nothing else registered in premium realtime for these views. After rotate/enable of the iCal feed the updated `ical_feed_url` arrives via `view_updated`.

### 3.7 i18n (English, `locales/en.json` of the web module; one-level nesting)
- `premium.viewType`: kanban "Kanban", timeline "Timeline", calendar "Calendar" (drop `premium.deactivated`).
- `kanbanView.addStack` "Add stack"; `kanbanViewStack`: uncategorized "Uncategorized", tryAgain "Try again"; `kanbanViewHeader`: stackBy "Stack by", stackedBy "Stacked by {fieldName}", customizeCards "Customize cards"; `kanbanViewStakedBy`: title "Group field", chooseField "Which single select field should the cards be stacked by?"; `kanbanViewOptionForm.selectOption` "Select option"; `kanbanViewStackContext`: createCard "Create card", editStack "Edit stack", deleteStack "Delete stack", delete "Delete {name}", deleteDescription "Are you sure that you want to delete stack {name}? Deleting the stack results in deleting the select option of the single select field, which might result into data loss because row values are going to be set to empty."
- `calendarViewType`: sharedViewText "Allow anyone to see the data in this view or sync events to your external calendar.", sharedViewEnableSyncToExternalCalendar "Sync to an external calendar", sharedViewDisableSyncToExternalCalendar "Disable external sync", sharedViewDescription "Paste this link into your calendar application", sharedViewTitle "Sync to an external calendar"; `calendarViewHeader`: displayBy "Display by", displayedBy "Displayed by “{fieldName}” field", labels "Labels"; `calendarMonthDay.hiddenRowsCount` "0 | 1 more... | {hiddenRowsCount} more..."; `calendarMonthDayExpanded.tryAgain` "try again"; `dateFieldSelectForm`: dateField "Which field would you like to use for this view?", noCompatibleDateFields "There are no date fields in this table, please create one first."; `selectDateFieldModal`: chooseDateField "Choose date field", save "Save"; `selectDateFieldContext.save` "Save".
- `timelineViewHeader`: dateSettings "Date settings", labels "Labels"; `timelineDateSettingsForm`: startDateField "Start date", endDateField "End date", noCompatibleDateFields "Date fields are missing in the table. Please create a start and end date field in the table first.", incompatibleFieldsErrorTitle "Incompatible fields", incompatibleFieldsErrorMessage "Fields are not compatible. Please choose two valid date fields in the table that use the same settings for 'include time' and use the same timezone for all collaborators.", forceTimezone "{timezone}", includeTime "date and time", dateOnly "date only"; `timelineTimescaleContext`: hour "Hour", day "Day", week "Week", month "Month", quarter "Quarter", year "Year", disabledTooltip "This option is available only for date fields with `include time` enabled."; `initTimelineViewSettings.settings` "Date settings"; `timelineGridRow.days` "0 | 1 day | {count} days".
- Reused core keys: `shareViewLink.copyURL`, `shareViewLink.generateNewUrl`, `gridView.deleteRow`, `error.requiredField`, `action.makeChoice`.

---------------------------------------------------------------------------------------------
## 4. MCP / assistant tool surface expected
Everything below must be possible through MCP/assistant using the generic view tools, with these type-specific parameters:
- create/update view of type `kanban` with `single_select_field`, `card_cover_image_field`; type `calendar` with `date_field`, `ical_public`; type `timeline` with `start_date_field`, `end_date_field`, `timescale`; read back includes `ical_feed_url`.
- list rows of a kanban view (per select option with limit/offset), of a calendar view (from/to timestamps, user_timezone, search, filters), of a timeline view (paginated); get/set field options (visible card fields and order).
- enable/disable the iCal feed and rotate the iCal slug (tool wrapping `RotateCalendarIcalSlugActionType`); make views public (generic).
- Create/edit/delete stacks = update the single select field's options (generic field tool). Move a card = update row (and optionally move row).
(There are existing assistant tools in the enterprise package that already mention timeline/kanban/calendar view creation; they rely on the view type identifiers and the field names above.)

---------------------------------------------------------------------------------------------
## 5. Edge cases, validation, limits
- Kanban: view without single select field returns 400 `ERROR_KANBAN_VIEW_HAS_NO_SINGLE_SELECT_FIELD` on both list endpoints; the stored field is nulled when trashed/deleted/converted. Limits: per-stack limit capped by `ROW_PAGE_SIZE_LIMIT` (error `ERROR_PAGE_SIZE_LIMIT`); negative or non-numeric top-level limit/offset fall back to defaults; malformed `select_option` -> 400. Option ids not belonging to the field are ignored (no stack). Empty `select_option` repeats mean "all". Filtering that matches zero rows still returns every requested stack with `count: 0`.
- Public endpoints: view must be `public` (else 401 `ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW` for password-protected without token / 404 `ERROR_*_DOES_NOT_EXIST` for non-public or unknown slug); password-protected views accept the JWT-like token header (core). Never return hidden fields, never allow filter/search/sort on hidden fields, view's saved filters/sorts that use hidden fields STILL apply (saved filter on hidden column must keep working). Row serializer uses `field_ids` allowed list. `row_metadata` is NOT offered publicly.
- Calendar: `from_timestamp` > `to_timestamp` -> 400 validation; range > 45 days -> 400; `limit` >100 or <1 -> 400; invalid `user_timezone` -> 400. Date-only vs datetime semantics above; a field with forced timezone ignores `user_timezone`. A date-capable formula field is allowed. iCal: `ical_public` false => 404 even though slug exists; re-enabling reuses slug; rotate on a view type that cannot be shared -> `ERROR_CANNOT_SHARE_VIEW_TYPE`; rotate by user without permission -> permission error; `.ics` limit = `BASEROW_ICAL_VIEW_MAX_EVENTS` (if unset unlimited); events with null date omitted; feed honours view filters and sorts and nothing from hidden fields; date-field-with-time but no forced tz: events are expressed in UTC.
- Timeline: both date fields must exist and be compatible before rows can be listed (400 `ERROR_TIMELINE_VIEW_HAS_INVALID_DATE_SETTINGS`); a field changed to non-date type afterwards -> `ERROR_INCOMPATIBLE_FIELD` on listing; same field may NOT be chosen for both (frontend excludes the other selection; backend does not forbid it - optional to add). Timescale invalid value -> standard 400 validation error. Rows with missing/invalid dates are still returned (shown as expandable stubs by the UI).
- Field options: created lazily; new fields default `hidden=True`, `order=32767`; unique per (view, field).
- Zero downtime: no schema changes needed beyond initial creation; keep `ical_*` columns nullable.

---------------------------------------------------------------------------------------------
## 6. Test checklist
Backend (pytest, use API client fixtures):
1. List rows w/o premium license is irrelevant (remove); not-in-workspace -> `ERROR_USER_NOT_IN_GROUP`; wrong/invalid view id -> 404 error code of the type.
2. Kanban: all rows grouped incl. `null`; specific `select_option` filter; per-option limit/offset; default limit capped; negative/invalid params; invalid select_option format; view filters; ad-hoc filters (`filter__...`, `filters` JSON advanced, precedence, invalid advanced filters error, override of view filters); view sortings applied per stack; field_options include; row_metadata include; create/update (incl. cover field validation, cross-table rejection)/duplicate (with cover)/undo-redo update; field options PATCH; import/export; field trashed clears reference; hierarchy of field options.
3. Kanban public: with/without single select field; password protected (no token, valid token, JWT); hidden columns excluded; view filters + query filters; limits capped; select_option param variants; adhoc `order_by` overrides view sorts; invalid/hidden order_by field errors.
4. Calendar: list all rows (day buckets), limit/offset per day, invalid from/to, too wide range, invalid limit/offset, invalid timezone, forced timezone vs user timezone vs date-only, search (with empty term), persistent view filters, ad-hoc filters (valid, invalid), create/update/duplicate with date field, create with different date-capable field types (date, formula date) and incompatible types rejected.
5. Calendar public: without date field, password variants, hidden columns not returned, cannot filter on hidden fields (query params, `filters` JSON, nested groups) but can on visible ones, saved view filter on hidden field still applied, limit/offset.
6. iCal: enable via view update (`ical_public` + `ical_feed_url` populated, slug generated once), disable keeps slug and feed 404, re-enable same url, rotate changes url and old url 404, feed content (PRODID, event count, summaries from visible fields in order, date vs datetime vs tz, dtstamp = updated_on, UID/location row url), `BASEROW_ICAL_VIEW_MAX_EVENTS` truncation, view filters applied, missing date field, invalid references, feed with date + select_related/link fields, unit tests for `make_dtstamp` and `description_maker`.
7. Timeline: view type creation, date field belongs-to-table check, compatibility check (time/timezone), listing paginated incl. count only, adhoc filters/sorts/search/field options/exclude/include fields, invalid settings error, public listing (hidden columns, filters, order, search only visible columns, advanced filters), create/update/undo-redo, export/import round trip with field ids remapped, `view_created` makes first field visible, visible/hidden field option helpers (with/without options, with always-visible date fields), `after_field_delete` nulling, snapshot skip for personal views outside workspace.
8. Action: rotate slug undo/redo.
Frontend (Vitest): view type hooks (fetch/refresh/updated/rowCreated/... and after-field handlers) for the three types; kanban store (fetchInitial/More, createdNewRow position & counts, updatedExistingRow moves, drag stop with/without sortings, rollback); calendar store (month fetch range, timezone getters, day bucketing of created/updated rows); timeline utils (`dateFieldsAreCompatible` table of cases mirrors backend); components: `CalendarMonthDay` create button & "more" link; `CalendarSharingIcalSlugSection` copy/rotate; `TimelineGridRow` drag/resize offset math; `TimelineGridRowFieldRules` renders registered component only for active+valid rules of known type.
E2E optional: create each view type, drag card, share/rotate ical link.

---------------------------------------------------------------------------------------------
## 7. Dependencies / core hooks
Present in core already (verify, nothing to add): ViewType extension points, view registries, `can_represent_date`, field rules registry (`baserow.contrib.database.field_rules.registries.field_rules_type_registry`, REST `/api/database/field-rules/{table_id}/`, permission ops `database.table.field_rules.read_field_rules` / `set_field_rules`, signals/ws `field_rule_added|updated|deleted`, frontend `fieldRules` store with `getRules({tableId})`, `hasRules`, `fetchInitial`), `BaseBufferedRowViewTypeMixin`, `bufferedRows` store/service, `ViewRotateSlugModal`, `ViewFieldsContext`, `RowCard`, `RowCreateModal`/`RowEditModal`, `viewDecoration` mixin, `ChooseSingleSelectField`, row move/batch endpoints accepting a view id, `reportHiddenRows`, `ICAL` runtime dependency (`icalendar` Python package) and settings `BASEROW_ICAL_VIEW_MAX_EVENTS`, `MAX_NUMBER_CALENDAR_DAYS`.
Must be provided by the rebuilt premium package (not in core): the three view types, models/migrations, API views/urls (mounted by the view types' `get_api_urls`), `ical_utils`, rotate action, frontend components/stores/services, the `timelineFieldRules` registry namespace and `TimelineFieldRuleType` base class (`@baserow_premium/timelineFieldRuleType`) which the enterprise-replacement date-dependency feature imports (path must remain stable or the dependent spec must import the new path).
Cross-feature: row-colouring decorators (`left_border_color`, `background_color`) and value providers (`single_select_color`, `conditional_color`) need `can_decorate=True` on these views and the `decorationsByPlace` wiring in cards/bars; personal views reuse these view types (ownership generic); date-dependency field rule (separate spec) consumes the Timeline overlay contract in 3.5; assistant/MCP tools consume view type ids; "export public view" is separate. The core decorator types currently inherit a license check (`PremiumDecoratorType`) - in the rebuild they have no check.
Note one core-side oddity: core docs for the ViewType `before_view_update` signature is `(values, view, user)`.

---------------------------------------------------------------------------------------------
## 8. Size & order
Backend (~7 items): (1) models+migration, (2) ViewTypes x3 (+import/export, field-option helpers), (3) kanban + calendar grouping handlers, (4) timeline queryset helpers + settings validation, (5) API views/serializers/urls/errors x3, (6) ical_utils + feed + rotate view + action, (7) tests. Roughly 2.5-3k LOC backend + 5k tests.
Frontend (~12 items): view types + plugin registration/routes/i18n; services; timeline utils + mixin; kanban store+components (largest: drag & drop); calendar store+components+ical sharing UI; timeline container/grid/row/headers/date settings; field-rule overlay glue + `TimelineFieldRuleType`; decorations wiring; tests. ~9k LOC (stores ~2.7k, components ~5k).
Suggested order: models/migration -> view types (kanban first) -> grouping handler + API -> timeline & calendar API -> iCal+action -> frontend view types/services/stores (kanban, calendar, timeline) -> components -> sharing/iCal UI -> field-rule overlay hook -> decorations -> tests/e2e.
