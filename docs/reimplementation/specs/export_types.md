# export_types: JSON, XML, Excel (xlsx) and File (zip) table exporters

Original location: `premium/backend/src/baserow_premium/export/` (exporter_types, serializers, utils),
registered in `premium/backend/src/baserow_premium/apps.py`; frontend
`premium/web-frontend/modules/baserow_premium/tableExporterTypes.js` and
`components/exporter/Table{JSON,XML,Excel,File}Exporter.vue`, registered in `plugin.js`.
Public-view export endpoints live in `premium/backend/src/baserow_premium/api/views/views.py`
(+ `urls.py`, `signers.py`).

## 1. Summary & user stories
Core Baserow only ships the CSV exporter. The premium add-on adds four more exporter types to the
core *table exporter registry*, so a user can export a grid view (or a whole table) as:
- `json`  (.json) - structured array of row objects (rich values: lists/objects preserved)
- `xml`   (.xml)  - `<rows><row>...</row></rows>` (rich values nested)
- `excel` (.xlsx) - single worksheet, all cells text, optional header row
- `file`  (.zip)  - a zip of the actual uploaded files held in File fields of the exported rows

Stories: a workspace member opens the export modal on a grid view, picks a type, sets options
(charset, include row id / primary field, header, group files by row), the job runs async, the UI polls
progress and offers a download link. An anonymous visitor of a publicly shared view whose owner enabled
[msg: setting label: permit exporting from a shared view] can also export (all four types) without any account.
NOTE: original gated all four behind the PREMIUM licence (backend `before_job_create` + frontend
`isDeactivated`). In the rebuild nothing is gated: drop the license check and the frontend deactivated
state / paid-features modal entirely.

## 2. Backend

### 2.1 Core framework (MIT core, read it)
- Registry: `baserow.contrib.database.export.registries.table_exporter_registry` (class
  `TableExporterRegistry`, name "table_exporter", also `get_option_serializer_map()`), item base class
  `TableExporter(Instance)` with: `type`, `file_extension` (with leading dot), `can_export_table`,
  `supported_views` (list of view type strings), `option_serializer_class`, `queryset_serializer_class`,
  hook `before_job_create(user, table, view, export_options)`.
- `baserow.contrib.database.export.file_writer`: `FileWriter`, `PaginatedExportJobFileWriter`
  (`write`, `write_bytes`, `write_rows(queryset, write_row, progress_weight=100)`; paginates 2000 rows/page,
  checks cancel/updates progress at most once per second, raises `ExportJobCanceledException`), and
  abstract `QuerysetSerializer` (constructor args: queryset, ordered_field_objects, include_row_id,
  include_primary_field; class flag `can_handle_rich_value`; `for_table`, `for_view`,
  `add_ad_hoc_filters_dict_to_queryset`, `add_ad_hoc_order_by_to_queryset`, `_get_field_serializer`;
  abstract `write_to_file(file_writer, **export_options)`).
- `baserow.contrib.database.export.handler.ExportHandler` (create_and_start_new_job,
  create_pending_export_job, run_export_job, clean_up_old_jobs, export_file_path), model
  `export.models.ExportJob` (fields user, table, view, exporter_type, state in
  pending/exporting/cancelled/finished/failed/expired, exported_file_name, error, created_at,
  progress_percentage, export_options JSON), Celery task `export.tasks.run_export_job` (soft limit 1h)
  and periodic `clean_up_old_jobs`, operation `database.table.run_export`
  (`export.operations.ExportTableOperationType`), `export.utils.view_is_publicly_exportable`.
- API: `baserow.contrib.database.api.export` - `POST /api/database/export/table/{table_id}/` (body = options,
  returns ExportJobSerializer) and `GET /api/database/export/{job_id}/`. Options validation picks the
  serializer by `exporter_type` from `table_exporter_registry.get_option_serializer_map()`
  (`BaseExporterOptionsSerializer` first, then the type's serializer; `DisplayChoiceField`s such as
  charset are converted to the real python value).  Everything the new exporters need already exists there;
  the rebuild only registers 4 instances and supplies serializers.
- All export-job options except `view_id`, `exporter_type`, `filters`, `order_by`, `group_by`, `fields`,
  `include_row_id`, `include_primary_field` are passed as kwargs to the exporter's `write_to_file`
  (so `export_charset`, `excel_include_header`, `organize_files` arrive as kwargs; unknown kwargs are
  swallowed via `**kwargs`).

### 2.2 Registration
In the premium app's `ready()`: `table_exporter_registry.register(...)` for the four types below, all with
`can_export_table = True`, `supported_views = ["grid"]` (GridViewType.type).

### 2.3 Option serializers (extend core `BaseExporterOptionsSerializer`)
Base (core) fields: view_id, exporter_type, export_charset (default "utf-8"), filters, order_by, group_by,
fields (list of field ids = order/selection), include_row_id (bool, default true), include_primary_field
(bool, default true).
- json: base serializer unchanged. xml: base serializer unchanged.
- excel: base + `excel_include_header` BooleanField default **true**, help "Whether or not to generate the
  field names as header row at the top of the Excel file."
- file: base + `organize_files` BooleanField default **true** (backend), help "Whether or not to group files
  by row id in the export." (Frontend form defaults it to false.)

### 2.4 Shared value pipeline
Per row, for each exported column, a serializer yields (db column name, field display name, value). Row id
column is the first column when `include_row_id`: key `"id"`, value the integer row id. Primary field is
dropped when `include_primary_field` false. Column set/order = the view's visible fields (optionally
reordered/restricted by `fields`). Null DB value -> `""` (empty string) for every type, otherwise
`field_type.get_export_value(value, field_object, rich_value=<serializer.can_handle_rich_value>)`.
JSON and XML and File serializers have `can_handle_rich_value = True`; Excel has it False (so Excel sees
the plain-string forms: lists become comma-separated CSV-quoted strings).
Per-field-type results (core `get_export_value`; reuse, do not re-invent):
- text/long text(plain)/url/email/phone/uuid: string (uuid -> str; long text with rich text enabled: user-file
  image refs in markdown are resolved to full URLs `![alt](url)`).
- number: if no prefix/suffix/thousand separator formatting configured: decimal_places==0 -> JSON integer;
  otherwise STRING with exact decimal places ("1.2", "-123.456"). With formatting -> formatted string
  (prefix + grouped integer part + decimal part + suffix, honouring the field's separator style).
- rating: integer. boolean: true/false (JSON bool; XML `true`/`false`; Excel "True"/"False").
- date / created_on / last_modified: string in the field's own display format: date format EU `%d/%m/%Y`,
  US `%m/%d/%Y`, ISO `%Y-%m-%d`; with time appended `" %H:%M"` (24h) or `" %I:%M %p"` (12h); datetimes first
  converted to the field's forced timezone if set (else UTC). (Constants in core `baserow.core.constants`.)
- duration: formatted string per the field's duration format (e.g. "1:01", "1:01:06.666", "1d 1h").
- single select: option value string. multiple select: JSON list of option values (rich).
- link row: list of the related rows' primary values, each mapped through the *target primary field's*
  own export (so nested lists/objects possible, e.g. a file primary gives a list of {visible_name,url}).
- file: list of `{"visible_name": str, "url": str|null}` (rich form; NO internal `name`, no size). url is
  the storage URL of the user file. (Non-rich: "visible (url)" CSV string.)
- multiple collaborators: list of `"First <email>"` strings (`"First <identity>"` for internal identities).
- created_by / last_modified_by: the user's email (or first name for internal identities); null -> "".
- formula/lookup/rollup/count/autonumber: delegate to the resolved result type (e.g. link formula ->
  object `{"url":..., "label":...}` (label omitted if none); array of collaborators -> list; count/autonumber
  -> integer; rollup/decimal -> string).
- password: boolean true if a password is set, `""` if null. form_view_edit_row: the row edit URL or "".
- button: `""` (rich: null mapped to ""). AI fields: text / choice string.
(See the sample outputs below for confirmation.)

### 2.5 JSON exporter (`type = "json"`, `.json`)
Output (encoded with `export_charset`): `"[\n"`, then each row as `json.dumps(obj, indent=4)` (object, keys in
column order), rows separated by `",\n"`, then `"\n]\n"`. Empty table -> `[\n\n]\n`.
Keys: field display names; duplicates made unique by appending `" 2"`, `" 3"`... (separator is a space).
Primary id key is `"id"`. Non-ASCII is escaped by default json.dumps (`ensure_ascii` default) - fine for any
charset. Example row:
`{"id": 2, "text": "text", "negative_int": -1, "negative_decimal": "-1.2", "rating": 3, "boolean": true,
"datetime_eu": "01/02/2020 01:23", "link_row": ["a","b",""], "file": [{"visible_name":"a.txt","url":"http://.../a.txt"}],
"multiple_select": ["D","C"], "multiple_collaborators": ["User2 <user2@example.com>"],
"formula_link_with_label": {"url":"https://google.com","label":"label"}, "count": 3, "password": true, "button": ""}`.
Empty list fields -> `[]`; empty scalar -> `""`.

### 2.6 XML exporter (`type = "xml"`, `.xml`)
Header line: `<?xml version="1.0" encoding="<export_charset>" ?>` newline `<rows>` newline; then one line per
row `<row>...</row>`; then `</rows>` + newline. Each row has a child element per column.
- Element name = field display name sanitised: every non-alphanumeric char (unicode isalnum) -> `-`; runs of
  `-` collapsed; leading/trailing `-` stripped; if the first char is a digit prefix `field-`; if empty use the
  fallback = DB column name with `_` replaced by `-` (e.g. `field-12`; the row id column is `id`). Then
  de-duplicated by appending `-2`, `-3`... (separator `-`). Example: "Long Text" -> `long-text`.
- Value encoding: bool -> `true`/`false`; dict -> child elements keyed by dict key (keys unescaped, e.g.
  `<url>`, `<label>`, `<visible_name>`); list -> sequence of `<item>...</item>` (nested lists give nested
  `<item>`); other -> `str(value)` XML-escaped (`& < >` only). Empty string / empty list / empty dict ->
  self-closing `<name/>` (`<item/>` for empty entries). null never occurs (becomes "").
- Example: `<file><item><visible_name>a.txt</visible_name><url>http://x/a.txt</url></item></file>`,
  `<multiple-select><item>D</item><item>C</item></multiple-select>`, `<password>true</password>`, `<button/>`.
Pretty-printing is irrelevant (comparisons ignore whitespace) but each row should be on its own line.

### 2.7 Excel exporter (`type = "excel"`, `.xlsx`)
Single worksheet, built with openpyxl in write-only (streaming) mode, saved straight into the job file
(`workbook.save`) - `export_charset` is ignored. Optional header row (when `excel_include_header` true)
with the field display names (preceded by `"id"` when row id included); the header uses the field's display
name even if duplicate. Data rows: every cell is the string form of the *non-rich* export value
(`str(value)`; e.g. integers "1", booleans "True"/"False", lists "a,b" CSV-quoted, null "" ). No numeric
typing, no styles, no column widths, default sheet name. Safety rules (must keep): strip XML-illegal control
chars (openpyxl `ILLEGAL_CHARACTERS_RE`, i.e. \x00-\x08,\x0b,\x0c,\x0e-\x1f) from every header/cell string
(tab/newline/CR kept); any string starting with `=` must be written as an explicit string cell (data type
"s", never a formula) to prevent formula injection. The Excel rows are held by openpyxl's write-only workbook
(temp file), not all in memory. Use any xlsx writer with equivalent behaviour.

### 2.8 File exporter (`type = "file"`, `.zip`)
Only File-type fields among the exported columns are considered (include_row_id/primary options still apply
to column selection). For each row (paginated), for every file in each file field, the stored user file is
added to a streaming zip (compression deflate, level = setting `BASEROW_DEFAULT_ZIP_COMPRESS_LEVEL`, default
5; the `zipstream` ZipStream class, aliased `ExportZipFile` in `baserow.core.storage`; files read from
`get_default_storage()` via `UserFileHandler().add_user_file_to_export` which dedupes identical zip names).
Zip member name: `organize_files=true` -> `row_<rowid>/<internal user file name>`; false -> `<internal user file
name>` flat (the internal, hashed stored file name, NOT the visible name; core helper
`baserow.contrib.database.fields.field_helpers.prepare_files_for_export(records, cache, zip, storage, prefix)`).
A file shared by several rows is written once in flat mode, once per row folder in organized mode. No manifest
or metadata file. Tables with no files produce a valid empty zip (zero entries) and the job still finishes.
Progress: row scan = first 15%, streaming zip chunks = remaining 85% proportional to cumulative file sizes
(clamped to 100). Ignores export_charset. Fields skipped: everything non-file.

### 2.9 Job interaction / lifecycle (core, unchanged)
Create (permission check `database.table.run_export` on table's workspace unless public) -> cancel the user's
other running jobs -> validate view/table support (errors `ERROR_TABLE_ONLY_EXPORT_UNSUPPORTED`,
`ERROR_VIEW_UNSUPPORTED_FOR_EXPORT_TYPE`, `ERROR_VIEW_NOT_IN_TABLE`) and filters/order (errors
`ERROR_FILTER_FIELD_NOT_FOUND`, `ERROR_VIEW_FILTER_TYPE_DOES_NOT_EXIST`, `ERROR_VIEW_FILTER_TYPE_UNSUPPORTED_FIELD`,
`ERROR_ORDER_BY_FIELD_NOT_FOUND`, `ERROR_ORDER_BY_FIELD_NOT_POSSIBLE`, `ERROR_VIEW_GROUP_BY_FIELD_NOT_SUPPORTED`)
-> persist job -> Celery task on commit. File written to storage under `settings.EXPORT_FILES_DIRECTORY`
("export_files") with name `<uuid4><file_extension>`; job serializer returns `url`, `progress_percentage`,
`state`, `exported_file_name`. Files expire after `EXPORT_FILE_EXPIRE_MINUTES` (60); cleanup every 5 min.
Exporter exceptions mark the job failed with error text. Action `ExportTableActionType` recorded.

### 2.10 Public view export (premium endpoints, MUST be kept)
- `POST /api/database/views/{slug}/export-public-view/` (AllowAny; operation `export_publicly_shared_view`):
  resolves the view by public slug (honours public-view password via authorization token; error
  `ERROR_NO_AUTHORIZATION_TO_PUBLICLY_SHARED_VIEW`, `ERROR_VIEW_DOES_NOT_EXIST`), validates options like the
  authenticated endpoint, ignores `view_id`, creates the job with `user=None` and returns the job with `id`
  replaced by a signed token (`itsdangerous.URLSafeTimedSerializer(SECRET_KEY, "export-public-view")`).
- `GET /api/database/views/get-public-view-export/{job_id}/` (AllowAny; `get_public_view_export`): loads the
  signed id (bad/tampered/expired -> `ERROR_EXPORT_JOB_DOES_NOT_EXIST`), only jobs with `user=None`, returns the
  job with id re-signed.
- Exemption: `view_is_publicly_exportable(user, view)` is true only when `user is None` and
  `view.allow_public_export` and `view.public`. Then no workspace permission check is done (core
  handler) and (original) no licence check. The view field `allow_public_export` (migration 0180) already
  exists in core; the toggle [msg: setting label: permit exporting from a shared view] is in the share-view UI. Public export lets
  anonymous users run any of the four types.
- Authenticated flow gating the original did: licence check in `PremiumTableExporter.before_job_create`
  -> remove.

### 2.11 Settings / migrations / limits
No new settings or migrations. Uses existing `BASEROW_DEFAULT_ZIP_COMPRESS_LEVEL`, `EXPORT_FILES_DIRECTORY`,
`EXPORT_FILE_EXPIRE_MINUTES`, `EXPORT_CLEANUP_INTERVAL_MINUTES`. No row-count limit; memory constant: rows
paginated 2000 at a time, JSON/XML written incrementally, xlsx via write-only workbook, zip streamed.
Task hard time limit 61 min. No websocket events (client polls job endpoint). Trash/undo: none.

### 2.12 Helper utilities (unit-testable pure functions in `export/utils.py`)
- `get_unique_name(data, base, count=None, separator="_")`: returns base if absent from dict keys else
  `base<sep>2`, `<sep>3`...
- `safe_xml_tag_name(name, numeric_prefix="tag-", empty_fallback="empty-tag")`: see 2.6.
- `to_xml(val)`: bool/dict/list/scalar encoder (2.6); `to_xml_elem(key, val)`: `<key/>` if val == "" else
  `<key>val</key>`. Escape via `xml.sax.saxutils.escape`.

## 3. Frontend
- Class `TableExporterType` in `web-frontend/modules/database/exporterTypes.js` (registry namespace
  `exporter`, registered via `$registry.register('exporter', ...)` in plugin.js; CSV is already registered
  in database plugin). Methods: getType, getIconClass, getName, getFormComponent, getCanExportTable,
  getSupportedViews, getFileExtension (defaults to type), isDeactivated/getDeactivatedText/ClickModal.
- Register in premium plugin: types `json`, `xml`, `excel` (file ext `xlsx`), `file` (file ext `zip`);
  icons `baserow-icon-file-code` (json, xml, file) and `baserow-icon-file-excel` (excel); all supported
  views `[GridViewType.getType()]`, `getCanExportTable() = true`. No deactivation (original disabled them
  without licence except on public pages): `isDeactivated` -> false always; drop PaidFeaturesModal.
- Form components (props: `loading: Boolean`; use core `form` mixin; each holds `values` reactive object
  whose keys are sent as export options; checkboxes labelled with `common.yes`):
  - TableJSONExporter / TableXMLExporter: CharsetDropdown (`export_charset`, default `utf-8`),
    checkbox `include_row_id` (default true) label "Include row ID", checkbox `include_primary_field`
    (default true) label "Include primary field" (labels reuse core keys `exportTableForm.includeRowId`,
    `exportTableForm.includePrimaryField`).
  - TableExcelExporter: checkbox `excel_include_header` (default true) [msg: checkbox label: include field names as a header],
    plus include_row_id / include_primary_field (both default true). No charset.
  - TableFileExporter: checkbox `organize_files` (default **false**) [msg: label: group files by row id].
- Core modal (`ExportTableModal`, `ExportTableForm`, `ExporterTypeChoice(s)`) already lists registered
  exporters, shows progress bar, polls job, triggers download; public-view page uses the public endpoints
  (page store `page/view/public`).
- i18n (premium `locales/en.json`): `premium.exporterType.json` "Export to JSON", `.xml` "Export to XML",
  `.excel` "Export to Excel", `.file` "Export files"; `tableJSONExporter.encoding` "Encoding";
  `tableXMLExporter.encoding` "Encoding"; `tableExcelExporter.includeHeader` "Include field names as
  header"; `tableFileExporter.organizeFiles` [msg: label: group files by row id]; share-view `allowPublicExportLabel`
  [msg: setting label: permit exporting from a shared view] and `publicViewExport.export` "Export" (already in core/other locale, check).
  Paid-feature copy ("Table export", exportsContent) -> drop.

## 4. MCP/assistant surface
- `export_table(table_id, exporter_type in {csv,json,xml,excel,file}, view_id?, options{export_charset,
  include_row_id, include_primary_field, fields[], filters, order_by, group_by, excel_include_header,
  organize_files, csv_*})` -> job object; `get_export_job(job_id)` -> state/progress/url;
  `list_export_types()` (types, extensions, option schemas). For shared views: `export_public_view(slug,
  options, password?)` and `get_public_view_export(signed_job_id)`.

## 5. Edge cases / validation
- Unknown `exporter_type` -> 400 `ERROR_REQUEST_BODY_VALIDATION`. Non-grid view -> `ERROR_VIEW_UNSUPPORTED_FOR_EXPORT_TYPE`.
- Duplicate field names: JSON `name`, `name 2`; XML `name`, `name-2`. Field name with only symbols (XML) ->
  `field-<id>` fallback; names starting with digit -> `field-` prefix; XML special chars in values escaped.
- Charset used for JSON/XML bytes and XML declaration; Excel/File ignore it.
- A new export cancels the user's other pending/exporting jobs; cancelled/expired job stops writer (no error).
- Missing underlying stored file during file export: core `add_user_file_to_export` is called without
  `skip_missing` (failure marks job failed).
- Excel cell sanitising (illegal chars, leading `=`) mandatory.
- Empty file export: valid zip, 0 members, state finished.

## 6. Test checklist
JSON: full per-field-type matrix output (above); duplicate names; no row id / no primary; charset.
XML: same matrix, escaping of names/values, name sanitising incl. fallback + duplicates, nested items,
self-closing empties. Excel: header on/off, strings only, no row id/primary variants, `=` cell stays string,
illegal control chars stripped (tab/newline kept). File: empty -> empty zip; flat vs `row_<id>/` layout; shared
file deduped in flat mode. Utils: get_unique_name, safe_xml_tag_name, to_xml. API: options defaults
(`excel_include_header` true, `organize_files` true), unsupported view type, public export (anonymous, with
`allow_public_export`, signed job id round trip, bad token -> not found, not-public/not-allowed -> refused).
No license tests needed (all enabled). Frontend: each form emits defaults; registry registers 4 types.

## 7. Dependencies / core hooks
All core pieces named in 2.1 already exist in MIT core. Needed from the rebuild: (a) premium-app `ready()`
registration of 4 exporters, (b) the two public-view export endpoints + signer (currently in premium
`api/views`; confirm URLs are included from the premium url config), (c) frontend registry registration.
Remove: `LicenseHandler`, `PREMIUM` feature checks, `PaidFeaturesModal`/`ExportsPaidFeature`. Dependencies
on Python packages: `openpyxl`, `zipstream-ng` (`zipstream.ZipStream`). Field-type `get_export_value`
methods are in core. Note a core snapshot of premium-only field types (AI field) appears in test matrix; their
export value is plain text/choice string.

## 8. Size & order
Backend ~S/M: utils (1), serializers (2), JSON (3), XML (4), Excel (5), File (6), registration (7), public
endpoints/signer (8, may already be ported), tests. Frontend ~S: tableExporterTypes.js, 4 small forms,
en.json keys, plugin registration. Suggested order: utils+tests -> JSON -> XML -> Excel -> File -> public
endpoints -> frontend forms -> e2e.
