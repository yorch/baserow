# Semantic search (enterprise) - behavioural spec

All features are always enabled in the rebuild. The original gated semantic search behind the
`SEMANTIC_SEARCH` feature (advanced plan / license check, a "paused" status, "paid feature" modal,
lock icon). In the rebuild none of that exists: there is NO license check, NO "paused" status, NO
paid-features modal. The only availability condition is technical: pgvector enabled AND
`BASEROW_EMBEDDINGS_API_URL` set.

Most of the generic machinery already lives in the MIT core (see section 7). The rebuild is the
plugin-side glue: models, field extension, updater type, vector table, search algorithm, service /
automation node / agent action, frontend field setting and service form.

## 1. Summary & user stories

- A workspace member editing a text-like field (Advanced tab of the field form) switches on
  "Semantic search". The field's values are then split into chunks, embedded by an external
  embeddings service, and stored in pgvector. The field shows an "indexing" state until done.
- Editing rows keeps the index current in the background (debounced, batched).
- Builders (Application Builder data sources, Automations, Agents) use a "Semantic search" service:
  given a text query (a formula), it returns the rows of a table ranked by meaning (hybrid with
  full-text word matching), with score, similarity and which field matched.
- Admins deploy the embeddings service (`embeddings/` in the repo, MIT) and set
  `BASEROW_EMBEDDINGS_API_URL`; pgvector is required in PostgreSQL.
- Semantic search is NOT exposed in grid view search, nor as a public REST endpoint of its own;
  it is reached only via the service type "local_baserow_semantic_search" (data source, automation
  action node, agent action tool). There is no dedicated "search endpoint".

## 2. Backend

### 2.1 Embeddings HTTP contract (service in /embeddings, already in core repo)
Base URL = `BASEROW_EMBEDDINGS_API_URL`.
- `POST /embed`, JSON body `{"texts": "<string>" | ["<string>", ...]}` -> 200
  `{"embeddings": [[float,...], ...]}`, one vector per text, same order. Model:
  all-MiniLM-L6-v2, 384 dims, L2-normalized (cosine == dot), texts truncated at 512 tokens.
- Errors: 400 `{"error": msg}` (bad JSON, missing `texts`, non-string, empty list, > 256 texts);
  413 body over 1 MiB (2**20 bytes); 499 client disconnected.
- `GET /health` -> `{"status":"healthy"}`.
- Client behaviour (core `baserow.core.embeddings`, already exists): batches by
  `BASEROW_EMBEDDINGS_TEXTS_PER_REQUEST` (default 8, clamp 1..256) and by 1 MiB body size; any
  httpx/JSON/shape error -> `EmbeddingsServiceError([msg: error: embeddings service unavailable])`
  (URL never leaked); count mismatch or too-many-dims -> error; shorter vectors zero-padded to
  `DEFAULT_EMBEDDING_DIMENSIONS` = 768 (pgvector column is 768 wide). `get_embedder(timeout)`,
  default 5 s; indexing uses 60 s.

### 2.2 pgvector concepts (core, exists)
`baserow.core.pgvector`: `is_pgvector_enabled()`, `try_enable_pgvector()`, `EmbeddingMixin`
(abstract model with fallback array column + optional vector column added post-migrate),
`DEFAULT_EMBEDDING_DIMENSIONS=768`. `vector_search_available()` (core embeddings) = embeddings URL
configured AND pgvector enabled.
Semantic search does NOT use `EmbeddingMixin`. It uses per-workspace dynamic tables, described below.

### 2.3 Domain model (app `baserow_enterprise`, module `semantic_search/models.py`; models must be
exported from `baserow_enterprise/models.py`)
1. `SemanticSearchField`: one-to-one to `database.Field` (related_name `semantic_search`, CASCADE);
   `status` char(16) choices `indexing|ready|error|incompatible`, default `indexing`. Existence =
   enabled. `incompatible` = a dependent field change made the value non-text; setting is kept,
   vectors deleted, reindexed automatically when text again.
2. `SemanticSearchPendingUpdate(AbstractPendingSearchDataUpdate)` (abstract in core
   `baserow.contrib.database.search.models`: `id` BigAuto, `field_id` int, `row_id` int null (null
   = all rows), `updated_on` auto_now with db_default Now; unique_together (field_id,row_id)).
   Extra nullable columns: `copy_vectors_from_field_id` (PositiveInt), `processed_until_row_id`
   (PositiveInt; resume cursor for all-row updates), `deletion_workspace_id` (Int; non-null = this
   row marks vectors of field/row for deletion). Partial index named `semanticsearchdeletion_idx` on
   (deletion_workspace_id, field_id, row_id) WHERE deletion_workspace_id IS NOT NULL. Default manager
   hides rows with `deletion_workspace_id` set; `objects_and_trash` manager shows all.
3. Dynamic per-workspace chunk table (not a migration): name
   `database_semantic_search_workspace_<workspace_id>_data`, created lazily on first indexing.
   Columns: `id` BigAuto PK, `field_id` int, `row_id` int, `chunk_index` smallint, `content_hash`
   char(32), `embedding` vector(768) NOT NULL. Unique (field_id,row_id,chunk_index) with a
   per-workspace-unique constraint name. HNSW index on embedding, cosine ops, m=16,
   ef_construction=64, created together with the (empty) table. Table is dropped when the workspace
   is permanently deleted (signal `permanently_deleted` sender "workspace"). Creation must tolerate
   races (duplicate table/object, unique violation) and cache existence (clear on create/drop).
   Chunk rows are intentionally not FK-linked; rows/fields are cleaned by the mechanisms below.
Migrations: one adding `SemanticSearchField` + `SemanticSearchPendingUpdate` (new tables, ZDM-safe);
one adding `LocalBaserowSemanticSearch` service model and `LocalBaserowSemanticSearchActionNode`
automation node model (new tables). pgvector extension is NOT created by these migrations; the
core post-migrate hook (`try_migrate_vector_fields`) enables it opportunistically.

### 2.4 Registries / extension points
- NEW plugin registry `semantic_search_field_type_registry` (name "semantic_search_field_type"),
  `SemanticSearchFieldType(Instance)` with `is_compatible(field)->bool` (default True),
  `get_values(field, queryset)->` queryset of `(row_id, value)` (cheap; used to detect change),
  `get_texts(field, value)->list[str]`. Registry method `get_for_field(field)` returns the type if
  the field-type name is registered and compatible else None. Registered types (type == field type
  name): `text`, `long_text`, `url`, `email`, `phone_number`, `formula`, `lookup`, `rollup`, `ai`.
  Text-like ones read the field's search expression (the same expression full-text search uses
  via `field_type.get_search_expression`) and return one text, truncated to
  CHUNK_SIZE*MAX_CHUNKS_PER_CELL chars (empty -> no texts). Formula/lookup/rollup compatible only
  if resulting type is in {text, char, url} (for array formulas: the array's item type). `ai`
  compatible only when its output type is the text output type (premium).
- `field_extension_registry` (core, `baserow.contrib.database.fields.registries.FieldExtensionType`)
  gets `SemanticSearchFieldExtensionType`, type "semantic_search".
- `search_data_updater_registry` (core, `...database.search.registries`) gets
  `SemanticSearchDataUpdaterType`, type "semantic_search".
- `settings_data_registry` (core `baserow.api.settings.registries.SettingsDataType`) gets
  type "semantic_search".
- `service_type_registry` gets `LocalBaserowSemanticSearchServiceType`;
  `automation_node_type_registry` gets `LocalBaserowSemanticSearchActionNodeType`;
  `agent_action_type_registry` (`baserow.contrib.agent.action_tools.registries`) gets
  `LocalBaserowSemanticSearchAgentActionType`. All registered in `apps.py` ready() (original in
  one function `register_semantic_search_features`) plus import of `receivers` module.
- Celery task `update_semantic_search_data(table_id)` must be importable from
  `baserow_enterprise.tasks` (task discovery list).

### 2.5 Field extension behaviour ("semantic_search")
Adds to every field's API representation (read) and field create/update request bodies:
- request: `semantic_search_enabled` (bool, optional).
- response: `semantic_search_enabled` (bool, true iff a `SemanticSearchField` exists) and
  `semantic_search_status` (string or null): null when disabled; else `unavailable` (instance lacks
  pgvector/embeddings), else the stored status `indexing|ready|error|incompatible`.
  (Original also returned `paused` for unlicensed workspaces: not in rebuild.)
- Queryset enhancement: `select_related("semantic_search")` / prefetch for field lists.
- after_create: if `semantic_search_enabled` true -> enable.
- after_update: if request carries true and not enabled -> enable; false and enabled -> disable
  (delete setting, mark vectors for deletion); if enabled but field became incompatible by the
  user's own change (type conversion, or formula changed to non-text) -> disable (setting dropped);
  if enabled+compatible+status `incompatible` after the update (e.g. formula converted to a text
  field) -> queue a full reindex. Fast path: no work when no new value, compatible, same type.
- enable errors (HTTP 400): `ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE` ("Semantic search requires
  pgvector and an embeddings service to be configured.") when not `vector_search_available()`;
  `ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED` ("Semantic search is not supported for fields of type
  {type}.") when type not registered/compatible. Implemented as DRF APIException subclasses (field
  views cannot know plugin exceptions). No license error in the rebuild.
- after_duplicate: if original enabled -> enable on the copy; if row data duplicated, copy vectors
  from the original (reuse) instead of re-embedding.
- export (`export_serialized`): `{"enabled": true}` if enabled, else `{}` (also `{}` for unsaved
  fields, e.g. Airtable import). `export_prepared_values` for undo/redo: `semantic_search_enabled`.
- import (`import_serialized`): if enabled, create the `SemanticSearchField` without starting
  indexing (rows not imported yet; row-search-data update or the periodic check queues it); reuse
  vectors only for a duplicate that is not a template and not structure-only (source field id =
  serialized id); skip queueing indexing when import config says reduce_disk_space_usage
  (templates/snapshots; indexed when installed). Snapshots (database with no workspace) only
  remember the flag, never queue.
- Trash: trashed fields/rows keep vectors (instantly searchable on restore). Permanent deletion
  (core signal `before_permanently_deleted` senders "table","field","row","rows") marks vectors for
  deletion. Field restored (`field_restored`) -> recompute compatibility and queue full reindex
  (rows created while trashed). Fields excluded from indexing/searching while trashed.
- Compatibility upkeep: on `field_updated`, `field_created`, `field_deleted` (and restored), for
  each related FormulaField with semantic search: compatible->incompatible => mark vectors for
  deletion + status `incompatible`; incompatible->compatible => queue full reindex.

### 2.6 Indexing lifecycle (updater type "semantic_search")
Built on core `SearchDataUpdaterType` (read it in core: queue/schedule/update/process_pending_updates
engine, singleton reschedule flag, periodic check every 15 min that starts tasks for tables with
pending updates and calls `delete_data_marked_for_deletion`). The rebuild implements these hooks:
- `queue_model` = SemanticSearchPendingUpdate, throttle 5 s, time budget =
  `BASEROW_SEMANTIC_SEARCH_TASK_TIME_BUDGET_SECONDS`, row batch size 100,
  `full_field_updates_cover_row_updates = False`.
- `should_queue()` = `vector_search_available()`.
- `queue(table, field_ids, row_ids)`: considers only enabled, non-trashed, non-incompatible fields
  of the table; no such field -> nothing. Per-row updates queued normally (row_id set). A queued
  full-field update (row_id null) must be deduplicated manually (nullable unique): if one exists,
  bump `updated_on`, clear deletion mark and reset `processed_until_row_id`; else create.
- Enabling a field queues a full update (optionally with `copy_vectors_from_field_id`), sets status
  `indexing`, broadcasts, and schedules the table task on commit.
- Processing a full update: first copy vectors from `copy_vectors_from_field_id` (INSERT..SELECT in
  SQL, ON CONFLICT DO NOTHING, no-op if source table missing) then clear that column; iterate rows
  by id ascending (including trashed rows) in batches of 100 after `processed_until_row_id`,
  saving progress only if the pending update was not re-queued since the pass started; stop between
  batches when the deadline passes (return "not complete" -> task reschedules); abort silently if
  the field was disabled/trashed/incompatible meanwhile; at the end delete chunks of rows that no
  longer exist (not all deletions go through trash).
- Processing row updates: grouped by field; rows no longer existing yield null value -> chunks
  removed.
- Change detection: for each cell compute md5 hex (32 chars) of a JSON of (embeddings URL,
  dimensions, chunk size, chunk overlap, max chunks per cell) plus the value; null for empty value.
  Compare with stored `content_hash` of chunk_index 0; unchanged -> skip. Therefore changing the
  URL or chunk settings reindexes everything lazily on the next full update.
- Chunking: use core `baserow.core.text_chunking.split_text(content,size,overlap)`; per cell at most
  `MAX_CHUNKS_PER_CELL` chunks. Embed in requests of max(64, TEXTS_PER_REQUEST) chunks; save each
  batch in one transaction: take a row lock on the `SemanticSearchField` (FOR UPDATE NO KEY) and only
  write if it still exists (so a concurrent disable wins), delete all chunks of the batch's rows for
  that field then bulk insert new chunks. Cells without text end with no chunks.
- Table prepare: skip if workspace null, or retry postponed; create vector table if missing.
- Failures: `EmbeddingsServiceError` -> task retries with exponential backoff: delay =
  min(60*2^(n-1), 900) s, state in cache key `semantic_search_retry_<table_id>`
  (kept delay+900 s); while postponed, `prepare` returns false. After 3 consecutive failures, fields
  with pending updates get status `error` (broadcast). Success clears counter. After each run, fields
  with no pending updates and not ready/incompatible become `ready` (broadcast).
- Status broadcast: websocket message type `semantic_search_field_status_updated` payload
  `{type, field_id, semantic_search_status}` sent via `page_registry.get("table").broadcast(payload,
  table_id=...)` on commit, only when indexing is possible.
- Deletion: `mark_for_deletion(workspace_id, field_ids, row_ids=None)` stores pending rows with
  `deletion_workspace_id`; field-level mark removes that field's row-level pending rows. The periodic
  `delete_data_marked_for_deletion` per workspace (own transaction, failures logged and isolated):
  delete chunks where a field-level mark exists, and chunks matching (field,row) marks, then delete
  the marks (only those with updated_on <= start of check). Marks are written on transaction commit.
  Missing vector table is ignored.
- Celery task `update_semantic_search_data(table_id)`: queue `export`, celery_singleton `Singleton`
  with `unique_on=table_id`, `raise_on_duplicate=True`, lock expiry max(3600, limit),
  soft_time_limit = budget+120, time_limit = soft+30; body = get updater type and `.update(table_id)`.

### 2.7 Search algorithm (`SemanticSearchHandler.search(fields, query, queryset, limit,
min_similarity)` -> list of matches, each `{row_id, field_id, similarity|None, relevance}`)
- Query truncated to CHUNK_SIZE chars, embedded once (embeddings failure -> `EmbeddingsServiceError`).
- Semantic part: similarity = 1 - cosine distance. If the filtered queryset has <= 2000 rows, compute
  exact distances over all candidate rows' chunks; else use HNSW index (set `hnsw.ef_search` =
  clamp(limit,40,1000) locally; if pgvector >= 0.8 also `hnsw.iterative_scan=relaxed_order`), fetch
  `min(limit*4*n_fields, 1000)` nearest chunks restricted to queryset rows via EXISTS, multiply
  chunk limit x4 up to 1000 while fewer than `limit` distinct rows. Per row keep the best chunk
  (and its field).
- Full-text part (only if the table supports full-text search): terms from the escaped query (max
  64), all terms must match (AND), ranked with Postgres ts_rank on the existing per-workspace
  full-text search table, at most 1000 rows ranked; run on the queryset and again restricted to the
  semantic matches so those get a rank too.
- Rows in full-text results but missing semantic result get similarity via exact lookup; rows not
  indexed at all keep `similarity=None` and the full-text field.
- relevance = 0.75*max(similarity,0) + 0.25*(rank / best_rank) (0 if no ranks). Optional
  `min_similarity` drops rows with (similarity or 0) < threshold. Sort by relevance desc, row_id asc;
  truncate to `limit`.
- A missing vector table yields no semantic results (no error).

### 2.8 Service type `local_baserow_semantic_search` (integrations)
Model `LocalBaserowSemanticSearch(LocalBaserowViewService, LocalBaserowFilterableServiceMixin)`
(core `baserow_enterprise`-agnostic bases in `baserow.contrib.integrations.local_baserow`; mirror the
list-rows service type, mixins `LocalBaserowSubjectReadableTablesMixin`,
`LocalBaserowTableRowsListServiceTypeMixin`, `LocalBaserowTableServiceFilterableMixin`,
`LocalBaserowViewServiceType`; dispatch types DATA and ACTION). Fields:
`search_all_fields` bool (default True, db_default True), `search_fields` M2M Field (related `+`),
`include_all_fields` bool (True), `included_fields` M2M Field, `search_query` formula field
(default "", simple_formula_fields), `max_results` positive smallint default 10,
`min_similarity` float null. Plus table/view FKs (null, SET_NULL), `filter_type` AND/OR, filters.
API (service create/update serializers): `search_all_fields` (ro bool), `search_field_ids` (list int),
`include_all_fields` (ro), `included_field_ids` (list int), `search_query` (formula),
`max_results` (int 1..`BASEROW_SEMANTIC_SEARCH_MAX_RESULTS`), `min_similarity` (float 0..1, null ok),
plus the standard filter fields.
Rules:
- Field choice semantics: `search_all_fields` = no explicit choice. Empty `search_field_ids` on
  change => all fields. If chosen fields later get deleted/disabled, the flag stays false so the
  search never widens. Chosen ids must be fields of the table with semantic search enabled, else
  400 `{"error":"invalid_field","detail":"One or more fields to search in aren't fields with
  semantic search enabled of the given table."}` (for included fields: "One or more included fields
  are not related to the given table."). Previously stored fields that were trashed or lost the
  setting remain tolerated. Changing table resets both choices to "all". Links to fields are
  replaced including trashed fields (so restored fields are not silently re-chosen).
- Deactivated when not `vector_search_available()`; dispatch raises `SemanticSearchNotAvailable`
  (same 400 code as above). (No license check.)
- Dispatch: resolve fields to search (chosen, else all enabled in table, excluding `incompatible`
  ones); none -> `ServiceImproperlyConfiguredDispatchException` ("The table has no fields with
  semantic search enabled." / [msg: error: no selected field is searchable anymore] /
  "The fields with semantic search can't be searched right now, because their values aren't text
  anymore."). Build queryset from view/filters/permissions like list rows; if an adhoc "only record
  id" is set restrict to it. Empty/blank query -> empty results. Result window: offset/count from
  dispatch context, hard max `min(service.max_results, setting)`; always search up to max_results
  then slice (so pages don't overlap); `has_next_page = len(matches) > limit`. Embeddings failure ->
  `UnexpectedDispatchException`.
- Result item JSON: `{"id": row_id, "row": {<row serialized with user field names, order removed>},
  "score": relevance, "similarity": float|null, "matched_field": "<field name>"}`; response
  `{"results":[...], "has_next_page": bool}`. Only fields in `included_field_ids` (or all) and those
  used by the page are loaded.
- Schema: properties `id`, `row` (object of field properties), `score` (number "Score"),
  `similarity` (number "Similarity"), `matched_field` (string "Matched field"); none sortable,
  filterable or searchable (adhoc refinements disabled). Paths into row are `["row", field]`;
  import_path/import_context_path rewrite field ids under `row`. sanitize_result keeps result props
  that are in allowed names.
- Import/export: `search_field_ids` and `included_field_ids` serialized as ids and remapped on import
  (unmapped dropped); `max_results` clamped to the setting on import.
- Formula to resolve: `search_query` as string, label 'property "Search query"'.
- Automation node type `local_baserow_semantic_search`
  (`LocalBaserowSemanticSearchActionNode(AutomationActionNode)`, service type above).
- Agent action type `local_baserow_semantic_search` (`changes_data=False`): default tool name
  `semantic_search`, description "Search the table for the rows that match the meaning of what you
  look for, also when they use other words. Phrase the query in natural language, as a short
  description of what you look for, rather than as keywords."; one required string input `query`
  ([msg: help text: natural-language search query]) wired to `search_query` via the tool-input formula;
  preview values `{table, search_query, max_results}`; tool result = results best-first, truncated
  to `ACTION_MAX_RESULT_CHARACTERS` (first overflowing row is cut using `fit_values`, flag
  `"truncated": true`, rest dropped); configuration error `search_field_ids: "unavailable"` when no
  searchable field remains.

### 2.9 Settings data & env vars
Settings-data type "semantic_search" -> in `GET /api/settings/` response key `semantic_search`:
`{"available": bool(vector_search_available()), "max_results": int}`.
Env vars (enterprise settings hook, ints, empty -> default):
`BASEROW_SEMANTIC_SEARCH_CHUNK_SIZE` 1000, `..._CHUNK_OVERLAP` 150, `..._MAX_CHUNKS_PER_CELL` 30,
`..._TASK_TIME_BUDGET_SECONDS` 240, `..._MAX_RESULTS` 100. Core (exist): `BASEROW_EMBEDDINGS_API_URL`
(default ""), `BASEROW_EMBEDDINGS_TEXTS_PER_REQUEST` (default 8, max 256). Docs table in
`docs/installation/configuration.md` already lists them.

### 2.10 REST API summary
No new URL paths. Changes to existing endpoints: field list/get/create/update/duplicate payloads
(see 2.5) on `/api/database/fields/...`; `/api/settings/` (key `semantic_search`); integration
service and automation node endpoints for type `local_baserow_semantic_search`; websocket message
`semantic_search_field_status_updated`. Operations/permissions: none new (uses existing field
update/read and service permissions; readable tables enforced by `LocalBaserowSubjectReadableTablesMixin`).
Undo/redo: via field update action `semantic_search_enabled` in prepared values; enabling/disabling
restores through the same extension. Action history: standard field update.

## 3. Frontend (enterprise web-frontend)
- New registry namespace `semanticSearchFieldType` (register in plugin.js `registerNamespace`):
  class `SemanticSearchFieldType` (`isCompatible(field)` default true) with subclasses `text`,
  `long_text`, `url`, `email`, `phone_number`, `formula`, `lookup`, `rollup`, `ai`. Formula-like:
  compatible if `formula_type` unknown (backend decides) or resulting type (array -> item type) in
  text/char/url. `ai`: compatible if `ai_output_type` (default 'text') === 'text'.
- Registry `fieldFormAdvancedSetting` (core `web-frontend/modules/database/fieldFormAdvancedSettingTypes.js`
  `FieldFormAdvancedSettingType`): register type "semantic_search" -> component
  `SemanticSearchFieldSetting`. Props `fieldValues`, `database`, `table`; emits `show`.
  UI: FormGroup label "Semantic search" with a switch (small). Disabled with tooltip when instance
  not available (unless already enabled, so it can be turned off) or type incompatible
  (unless "kept" = enabled with status `incompatible`). Reads `settings/get().semantic_search.available`.
  Below: error text, status message, helper description, and when status `indexing` a spinner line.
  Submits `{semantic_search_enabled}` only when compatible or kept (else submits nothing, so
  conversion to incompatible disables on the backend). Handles error codes
  `ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE` and `ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED` by showing the
  matching message and emitting `show` (opens the section). No paid feature modal / lock icon.
  Styles: dedicated SCSS `semantic_search_field_setting.scss` imported by the enterprise
  components bundle: `.semantic-search-field-setting__updating` (flex, 6px gap, 12px, palette
  neutral-900) and `__spinner` (12px loading mixin, blue-500). Use `$palette-*`, BEM, composition
  API preferred.
- Realtime (enterprise `realtime.js`): register event `semantic_search_field_status_updated` ->
  commit `field/SET_ITEM_VALUES` `{id: field_id, values: {semantic_search_status}}`.
- Service type (registry `service`) `LocalBaserowSemanticSearchServiceType` extends the core
  `LocalBaserowListRowsServiceType`: type `local_baserow_semantic_search`, name "Semantic search",
  description [msg: description: finds rows whose meaning best matches a query], icon
  `iconoir-search`, order 25, no adhoc header (results are relevance-ordered), row schema under
  `row` (default collection fields use `current_record.row`; prepareValuePath maps field id to
  title under `row`; record name = primary field value), max result limit = `service.max_results`,
  error [msg: error: search query property missing] if `search_query` has no formula, `isAvailable()` from the
  settings, deactivated reason [msg: error: semantic search not configured on this instance].
- Form `LocalBaserowSemanticSearchServiceForm`: table selector, then ServiceRefinementForms with a
  leading "Search" tab (filter-only refinement) containing settings component
  `LocalBaserowSemanticSearchSettings`; values: table_id, view_id, search_all_fields,
  search_field_ids, search_query (formula), include_all_fields, included_field_ids, max_results
  (default 10, integer >= 1 and <= settings max), min_similarity (null or 0..1), filters,
  filter_groups, filter_type. Choosing fields sets the "all" flag = (list empty). Changing table
  clears both choices. Settings component: formula input (search query), info Alert when no
  searchable field, multi-select dropdown of searchable fields, multi-select of returned fields,
  number inputs max results and min similarity.
- Automation node type (registry `automationNode`) `local_baserow_semantic_search` (order 5.5, data
  type array, label template [msg: title: semantic search in a named table]).
- Agent tool presentation type `local_baserow_semantic_search` (offered in setup) with labels.
- i18n (English, enterprise `locales/en.json`, keep one-level nesting):
  serviceType.{localBaserowSemanticSearch "Semantic search", localBaserowSemanticSearchDescription,
  semanticSearchUnavailable [msg: error: semantic search not configured on this instance], errorSearchQueryMissing
  [msg: error: search query property missing]}; nodeType.localBaserowSemanticSearchLabel "Semantic search in
  {tableName}"; semanticSearchFieldSetting.{label "Semantic search", description "Makes it possible to
  find rows by the meaning of this field's values, also when they don't contain the exact words. Can
  be used in the semantic search action.", unavailable "Semantic search requires pgvector and an
  embeddings service to be configured on this instance.", incompatible "Semantic search isn't
  supported for this field type.", indexing "Indexing values for semantic search...", statusError
  [msg: notice: values not indexed because embeddings failed; retried automatically],
  statusUnavailable "Indexing is paused because semantic search isn't configured on this instance
  anymore.", statusIncompatible "Indexing is paused because this field's value isn't text anymore,
  for example because a field it uses was deleted. It continues automatically when the value is text
  again."}; localBaserowSemanticSearchForm.{fields "Fields to search in", fieldsPlaceholder "All fields
  with semantic search", fieldsHelper [msg: help text: blank means every semantic-search field is searched],
  searchFieldsGone [msg: warning: none of the chosen searchable fields remain; pick new ones],
  noFieldsTitle [msg: empty state: no field can be searched by meaning], noFields "In the table, open
  a text field's settings, go to Advanced and switch on Semantic search. Its rows can be searched once
  indexing finishes.", searchQuery "Search query", searchQueryHelper "Rows are ranked by how close
  their meaning is to this text.", searchQueryTooltip "The score of a result mostly depends on how
  similar its meaning is to the query, and partly on whether it contains the words of the query. Each
  row is returned once, with the field that matches best.", searchQueryPlaceholder "For example: How
  to create a field?", includedFields "Returned fields", includedFieldsHelper "Leave empty to return
  every field.", includedFieldsPlaceholder "All fields", includedFieldsGone "None of the chosen fields
  exist anymore, so no values are returned. Pick the fields to return.", maxResults "Maximum results",
  maxResultsHelper "Up to {max}.", minSimilarity "Minimum similarity", minSimilarityHelper "From 0 to
  1. Weaker matches are left out.", minSimilarityTooltip "Rows of which the meaning is less similar to
  the search query are left out, even if they contain its words. It's compared with the Similarity
  value of each result.", minSimilarityPlaceholder "No minimum"}; agentSemanticSearch.{tool "Search
  rows by meaning", toolRunning "Searching rows by meaning…", toolDone "Rows searched by meaning",
  filters "Filters"}. Drop the paid-feature keys (enterpriseFeatures.semanticSearch*, `statusPaused`,
  `enterprise.deactivated` use) and the paid-feature image.

## 4. MCP / assistant tool surface
- Field-level: set `semantic_search_enabled` on a text/long text/url/email/phone/formula(text)/lookup/
  rollup/AI(text) field via create/update field; read `semantic_search_enabled` and `semantic_search_status`.
- Search: the agent action "semantic_search" (query string -> ranked rows) and automation/data source
  service. The AI assistant `search_user_docs` tool uses core embeddings separately and is NOT part
  of this feature.

## 5. Edge cases, validation, limits
- Empty/whitespace query -> empty result, not an error. `max_results` 1..env max (default 100);
  stored higher values (import / lowered env) clamp at dispatch/import.
- `min_similarity` 0..1 inclusive; rows only matched by words have similarity null and are dropped
  when a threshold is set (null counts as 0).
- Unindexed rows still match via full-text words only. Trashed rows are indexed but excluded from
  results by the queryset.
- Embedding failure while enabling does not fail the field update; it shows `indexing` then `error`
  after 3 failures, retries continue with backoff up to 15 min.
- Disable during indexing: in-flight batch must not write chunks (lock check).
- Re-enable before vectors were purged: marks are cleared, vectors reused by hash.
- Row permanently deleted via paths that bypass the trash: stale chunks removed at the end of the
  next full update.
- Workspace deleted: vector table dropped. Table/field permanently deleted: chunks marked and purged
  by the periodic job.
- pgvector or embeddings URL removed later: status shows `unavailable`; no indexing/queuing;
  re-enabling later resumes (periodic check or next change queues a full update since
  `queue` falls back to full updates when indexing is not possible).
- Text beyond CHUNK_SIZE*MAX_CHUNKS_PER_CELL chars is not searchable.
- Errors: `ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE`, `ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED` (400),
  `invalid_field` (400, service fields), dispatch exceptions listed in 2.8.

## 6. Test checklist
Field extension: enable/disable on each supported type; unsupported type -> 400 code; unavailable
instance -> 400 code; response fields and statuses; duplicate (with/without data) copies setting and
vectors; export/import round trip incl. reduce-disk-space and duplicate reuse; type conversion to
number disables; formula to non-text -> `incompatible` then back -> reindex; trash/restore field
keeps/reindexes; permanent delete marks and purge removes chunks; workspace delete drops table.
Updater: queue dedupe of full updates; row update batches; hash skip of unchanged cells; chunking and
max chunks; deadline resume via `processed_until_row_id`; re-queue during pass restarts; embeddings
failure -> retry delay schedule and `error` after 3; status broadcasts; singleton task params;
concurrent disable lock. Search: exact path (<=2000 rows) and HNSW path (>2000, iterative expansion),
hybrid scoring, min_similarity, tie-order determinism, filters/permissions respected, missing table.
Service: validation of field ids, flags semantics after field deletion, import/export remap, dispatch
output shape/schema, pagination via has_next_page, agent action truncation and config error,
automation node. Settings data. Frontend unit tests: field setting component (disabled reasons, error
codes, indexing display, submit values), realtime event, service form validation, service type
availability.

## 7. Dependencies / core hooks
Already in core (verified present): `baserow.core.embeddings` (embedder, `vector_search_available`),
`baserow.core.pgvector`, `baserow.core.text_chunking.split_text`,
`baserow.contrib.database.search.registries.SearchDataUpdaterType` / `search_data_updater_registry`,
`...search.models.AbstractPendingSearchDataUpdate`, `FieldExtensionType`/`field_extension_registry`,
`SettingsDataType`/`settings_data_registry`, `page_registry`, `SearchHandler` (full-text tables,
`can_use_full_text_search`, `escape_query`, `search_config`, `get_workspace_search_table_model`),
`safe_django_schema_editor`, `GeneratedModelAppsProxy`, trash signals, agent action registry,
automation node registry, frontend `FieldFormAdvancedSettingType`. Core must also provide the
embeddings container image (`embeddings/`) and env vars above.
Cross-feature: premium AI field output type (`TextAIFieldOutputType`) used by the `ai` semantic type
(import lazily; if premium AI field is rebuilt elsewhere, keep the same check); agents (agent action
tools) and automation nodes features; the `LocalBaserow*` service base classes in core integrations.
Remove: `SEMANTIC_SEARCH` feature constant checks, `LicenseHandler` use, paid feature registration,
`paused` status. Verify core's database app hook (`apps.py` search data updater registration/`pgvector`
post-migrate hook) already schedules all updaters generically; if the schedule call for row changes
does not pass `field_ids`/`row_ids` to each updater's `queue`, add that.

## 8. Size & order
Backend ~12 work items: models+migrations; field-type registry+9 types; vector table helper; handler
(enable/disable/status/compat/search); updater type; task; receivers; field extension; settings data;
service type+model+migration; automation node; agent action; env settings. Frontend ~7 items:
field-type registry, field setting component+scss, realtime, service type+form+settings, automation
node, tool presentation, en.json. Tests ~6 backend modules, ~4 frontend specs.
Order: models/migrations -> registries/field types -> vector table -> handler indexing -> updater+task
-> receivers -> field extension -> settings data -> search algorithm -> service type -> node/agent
action -> frontend field setting + realtime -> frontend service/node/agent -> tests/docs.
