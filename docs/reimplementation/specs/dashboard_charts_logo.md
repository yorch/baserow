# Dashboard chart widgets, grouped-aggregate service, and "hide Baserow logo" (spec: dashboard_charts_logo)

Clean-room behavioural spec. All features are ALWAYS ENABLED in the rebuild (no license/feature gating anywhere).
Where the original gated something this is marked **[GATE-REMOVE]**.

Packages: rebuilt code lives where the proprietary code lived: `premium/backend/src/baserow_premium/...`,
`premium/web-frontend/modules/baserow_premium/...`, `enterprise/...` (only the builder-branding decorator and the
enterprise graph element reuse of Chart). Core pieces already in MIT core are named so you can read them.

---------------------------------------------------------------------------------------------------
## 1. Summary & user stories

1. A dashboard editor adds a **Chart** widget (variations: Bar chart, Line chart) or a **Pie chart** widget
   (variations: Pie, Doughnut). Choosing a variation sets the widget's `default_series_chart_type`.
2. The editor configures the widget's data: table (+ optional view), filters, one or more **series**
   (field + aggregation, e.g. "Price - sum"), at most one **group by** (a field, or "Row id"), optional **sorts**,
   optional **maximum buckets**. Each series can individually get a **chart type** (bar/line for chart widgets;
   pie/doughnut for pie widgets) and a **colour**.
3. The widget renders the dispatched data with Chart.js (bar, line, pie, doughnut; mixed bar+line allowed).
4. Dashboards can be shared publicly (core feature, already exists, incl. optional password). The owner can
   toggle **[msg: setting label: hide the Baserow logo on shared dashboards]**; when hidden, the public dashboard and its password page don't
   show the Baserow logo.
5. Published builder (application builder) apps show a "Made with Baserow" badge (with a "Report abuse" link); in the
   rebuild the badge is not shown when the "no branding" capability is on, which is always -> see section 2.9.
6. The same chart component (`Chart.vue`) is reused by the (separately specced) enterprise builder **graph element**.
7. Users/agents can do all of the above via the AI assistant and MCP tools (core dashboard tool layer already exists).

---------------------------------------------------------------------------------------------------
## 2. Backend

### 2.1 Core extension points (all in MIT core - READ THESE)
- `baserow.contrib.dashboard.widgets.registries.WidgetType` / `widget_type_registry` (also `DisplayWidgetTypeMixin` in
  `baserow.contrib.dashboard.widgets.mixins`, `WidgetGridLayout`/`UpdatedWidget` in `...widgets.types`,
  `WidgetImproperlyConfigured` in `...widgets.exceptions`, `WidgetDict` in `baserow.contrib.dashboard.types`).
- `baserow.contrib.dashboard.widgets.models.Widget` (base model; widgets are polymorphic).
- `baserow.contrib.dashboard.data_sources.handler.DashboardDataSourceHandler` (`create_data_source`,
  `delete_data_source`, `find_unused_data_source_name`), `...data_sources.models.DashboardDataSource`.
- `baserow.core.services.registries.service_type_registry`, `ServiceType`, `ListServiceTypeMixin`, `DispatchTypes`;
  `baserow.contrib.integrations.local_baserow.service_types.LocalBaserowViewServiceType`;
  `baserow.contrib.integrations.local_baserow.mixins.LocalBaserowTableServiceFilterableMixin`;
  `baserow.contrib.integrations.local_baserow.models` (`LocalBaserowViewService`, `LocalBaserowFilterableServiceMixin`).
- Aggregation implementations in `baserow.contrib.database.fields.field_aggregations` (`CountFieldAggregationType`,
  etc.; base `FieldAggregationType` in `baserow.contrib.database.fields.registries`; `AnnotatedAggregation` in
  `baserow.contrib.database.views.utils`).
- Tool layer: `baserow.contrib.dashboard.tools.registries` (`WidgetToolType`, `widget_tool_type_registry`, `KEEP`,
  `changed_keys`), `...tools.types` (`BaseModel`, `Title`, `Description`, `TableId`, `ViewId`, `AggregationType`),
  `...tools.widgets` (shared list/get-data/create/update/delete widget tools), `...mcp.widgets.tools`.
- Dashboard sharing: `baserow.contrib.dashboard.models.Dashboard` (already has `show_logo` BooleanField,
  default True), `DashboardHandler.update_sharing`, `DashboardService.update_sharing`,
  `UpdateDashboardSharingActionType`, `DashboardSharingView` (`PATCH /api/dashboard/{id}/sharing/`),
  public API in `baserow.contrib.dashboard.api.public` (`PublicDashboardInfoView`, `PublicDashboardAuthView`,
  `PublicDashboardDataSourceDispatchView`, auth-info serializer exposing `show_logo`).
- Builder: `baserow.contrib.builder.application_types.BuilderApplicationType.public_serializer_mixins`,
  `baserow.contrib.builder.api.serializers.BuilderSerializer`; frontend registry `builderPageDecorator`
  (namespace registered in `web-frontend/modules/builder/plugin.js`, consumed by `PublicPageContent.vue` and
  `PagePreview.vue`).

Premium `apps.py ready()` must register (in this order, after the aggregation types):
1. `grouped_aggregation_registry` (new, `baserow_premium.integrations.registries.GroupedAggregationTypeRegistry`,
   `name = "grouped_aggregations"`, raises `AggregationTypeDoesNotExist`/`AggregationTypeAlreadyRegistered`) with the
   existing core aggregation classes: count, empty_count, not_empty_count, checked, not_checked, empty_percentage,
   not_empty_percentage, checked_percentage, not_checked_percentage, unique_count, min, max, sum, average, std_dev,
   variance, median. (Identifiers = each class's `type`. Note core does not define all of them: "checked",
   "not_checked", the "*_percentage" ones and "median"/"unique_count" must exist as `FieldAggregationType`s in
   `field_aggregations`; check core, add missing ones there. `decile`, `range`, `distribution` are NOT registered.)
2. `service_type_registry.register(LocalBaserowGroupedAggregateRowsUserServiceType())`
3. `widget_type_registry.register(ChartWidgetType())`, `register(PieChartWidgetType())`
4. `widget_tool_type_registry.register(ChartWidgetToolType())`, `register(PieChartWidgetToolType())`

### 2.2 Domain model

Shared: `ChartSeriesChartType` (TextChoices): `BAR`="Bar", `LINE`="Line" (module `baserow_premium.charts`; the
enterprise graph element also imports it). `PieChartSeriesChartType`: `PIE`="Pie", `DOUGHNUT`="Doughnut".

**Service model `LocalBaserowGroupedAggregateRows`** (extends `LocalBaserowViewService` + `LocalBaserowFilterableServiceMixin`)
- `bucket_limit` PositiveInteger null/blank (null = server maximum).
Related models (premium app, `baserow_premium.integrations.local_baserow.models`):
- `LocalBaserowTableServiceAggregationSeries`: `service` FK(core Service, related_name `service_aggregation_series`,
  CASCADE), `field` FK(database.Field, null, CASCADE), `aggregation_type` Char(48, default ""), `order` PositiveInt;
  ordering (`order`,`id`). A series may be saved with no field/aggregation yet (incomplete).
- `LocalBaserowTableServiceAggregationGroupBy`: `service` FK (related_name `service_aggregation_group_bys`),
  `field` FK(null = "group by row id"), `mode` Char(16) choices `complete`("Complete selection") / `individual`
  ("Each selected option"), default `complete` (db_default too), `order`; ordering (`order`,`id`).
- `LocalBaserowTableServiceAggregationSortBy`: `service` FK (related_name `service_aggregation_sorts`),
  `sort_on` choices `SERIES`/`GROUP_BY`/`PRIMARY`, `reference` Char(255), `direction` choices `ASC`/`DESC`, `order`.

**Widget models** (`baserow_premium.dashboard.widgets.models`, both extend core `Widget`)
- `ChartWidget`: `data_source` FK(`dashboard.DashboardDataSource`, PROTECT), `default_series_chart_type`
  Char(4) choices ChartSeriesChartType default/db_default `BAR`.
- `ChartSeriesConfig`: `widget` FK(ChartWidget, CASCADE, related_name `series_config`), `series` FK(aggregation series,
  CASCADE), `series_chart_type` Char(4) default `BAR`, `series_color` Char(9, null, blank). Unique constraint on `series`
  (name `unique_series`).
- `PieChartWidget`: same as ChartWidget but `default_series_chart_type` Char(10) choices PieChartSeriesChartType default
  `PIE`.
- `PieChartSeriesConfig`: same as ChartSeriesConfig, unique constraint name `pie_chart_unique_series`, chart type default `PIE`.
All new tables -> fresh migrations (new tables need no db_default concerns; any new column on existing tables must have
db_default/null). `ChartWidget.data_source` PROTECT is deliberate: delete the widget first, then its data source
(done in `after_delete`).

### 2.3 Widget types

Both are `DisplayWidgetTypeMixin` widget types sharing a mixin (`SeriesConfigMixin`).

| | `chart` | `pie_chart` |
|---|---|---|
| model | ChartWidget | PieChartWidget |
| grid layout (default w/h, min w/h, max w/h) | 6/9, 3/8, 6/16 | 3/9, 3/8, 6/16 |
| chart types | BAR, LINE | PIE, DOUGHNUT |

Serialized (response) widget fields beyond the base ones: `data_source_id` (int, required=false), `series_config`
(list), `default_series_chart_type`. Request (create/update) accepts `series_config` and `default_series_chart_type`
(plus base title/description/etc). `series_config` item: `{series_id:int, series_chart_type: choice(of that widget's types),
series_color: optional hex string or null}`; `series_color` regex `^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$`;
when null/absent it is omitted from the representation.

Behaviour:
- **Create**: a `DashboardDataSource` is created automatically (name = first free name of the form
  "WidgetDataSource", "WidgetDataSource 2", ... via `find_unused_data_source_name`) with service type
  `local_baserow_grouped_aggregate_rows`; widget references it. **[GATE-REMOVE]** original required PREMIUM in
  `before_create`.
- **Delete**: widget deleted (trash) and its data source deleted (`after_delete`).
- **Update** (`after_update`) when `series_config` supplied: reconcile with existing configs by `series_id`:
  - each `series_id` must belong to the widget's data source service (`service_aggregation_series`), else
    `WidgetImproperlyConfigured([msg: error: series id unusable with this widget])`
  - duplicates in the request -> `WidgetImproperlyConfigured([msg: error: series id repeated])`
    (also on DB IntegrityError)
  - existing entries are updated (chart type; colour only if key given - otherwise colour kept), unknown ones created
    (type defaults to the widget's `default_series_chart_type`, colour from request or null); configs whose series is
    not listed are deleted.
- **Series config sync helper** `series_config_for(widget, restyle=False)`: returns one entry per series of the data
  source; existing series keep their type unless `restyle` (then all take the widget default); no colour key (so colour
  is preserved by the following update). Used by the tool layer.
- `enhance_queryset`: prefetch `series_config`.
- **Import/export** (`EasyImportExportMixin` flow): exported JSON contains `data_source_id` (the old id),
  `series_config` (list of `{series_id, series_chart_type, series_color?}` - colour only when set) and
  `default_series_chart_type`. On import `data_source_id` is remapped via `id_mapping["dashboard_data_sources"]`
  (so data sources are imported before widgets) and each `series_id` via `id_mapping["service_aggregation_series"]`
  (filled when the service is imported - see 2.4); configs are bulk-created.

### 2.4 Service type `local_baserow_grouped_aggregate_rows` ([msg: label: group and summarize rows])

Class `LocalBaserowGroupedAggregateRowsUserServiceType`, integration type `local_baserow`, `dispatch_types=[DATA]`,
a list-type service (`ListServiceTypeMixin`), filterable (same filters/`filter_type`/search as other table services).
**[GATE-REMOVE]** `is_deactivated/raise_if_deactivated` (feature "builder_grouped_aggregate_rows") -> always active.

Settings (Django settings, read via env in `premium` settings module):
- `BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_SERIES` (int, default 3): max series per service.
- `BASEROW_PREMIUM_GROUPED_AGGREGATE_SERVICE_MAX_AGG_BUCKETS` (int, default 10, must be >=1, startup error otherwise):
  max buckets incl. "Other".
(Document in docs env-var list.)

Service REST/serializer fields (service REST is the core dashboard data-source API, see 2.5): besides standard table
fields (`table_id`, `view_id`, `integration_id`, filters...):
- `aggregation_series`: list of `{id?:int, field_id:int|null, aggregation_type:string, trashed:bool(read-only)}`
  (source `service_aggregation_series`)
- `aggregation_group_bys`: list of `{order(read-only), field_id:int|null, mode, trashed(read-only)}`
- `aggregation_sorts`: list of `{order(read-only), sort_on, reference, direction}`
- `bucket_limit`: int|null, min 1, max = server max buckets
Public (anonymous visitors of shared dashboards) serializer exposes only `aggregation_series` and `aggregation_group_bys`
(+ standard public service fields). Sorts/filters stay private.

Validation (errors are DRF ValidationErrors with these codes):
- series count > MAX_SERIES -> code `max_length_exceeded`
- aggregation type not in registry -> `invalid_aggregation_raw_type`
- series field not in table -> `invalid_field`; field incompatible with aggregation (`field_is_compatible`) ->
  `invalid_aggregation_raw_type`
- same (field, aggregation) pair twice (only if both set) -> `invalid_aggregation_raw_type`; several empty series ok
- series referencing an unknown id -> `invalid_series`
- group bys: max 1 (`max_length_exceeded`); field must be in table (`invalid_field`) and `check_can_group_by`
  with the default sort type (`invalid_field`); `field_id: null` = group by row id
- sorts: `reference` must be one of the allowed references: `field_{id}_{aggregation_type}` for each complete series, plus
  `field_{groupByFieldId}` (or primary field id when grouping by row id) -> else code `invalid`
- `bucket_limit` validated against current server max
Update semantics: series are matched by `id` (keeps id, updates field/aggregation/order); entries without id are
created; omitted ones deleted; `order` is 1-based by list position. Group bys and sorts are replaced wholesale.
Changing the table drops series, group bys, sorts (and filters via frontend). Changing series/group bys prunes sorts
whose reference is no longer valid. Prefetched relation caches must be invalidated after update.

Schema (`generate_schema`/`generate_public_schema`): array of objects with properties: `id` (string), the group-by
field's db column (primary field if group by row id; public schema only exposes minimal metadata via
`serialize_public_field`), and for each complete series `field_{fid}_{aggregation}` with title
"{field name} {aggregation_type}" and result schema from the aggregation type, with metadata. Property names must be
disambiguated if human names collide. `get_context_data` returns `{"fields": {db_column: serialized group-by field}}`
(public variant uses public field serialization) - the frontend needs it to format labels.

**Dispatch result** (data endpoint payload `data`): `{"results": [ {...row...}, ... ], "has_next_page": false}`.
Each row: `id` (string label of the bucket - the group-by value's human readable text, `"Result"` when no group by,
`"OTHER_VALUES"` for the overflow bucket; made unique by suffixing e.g. " (2)" for duplicates; falls back to "-"),
the group-by field's value under its db column key (field_{id}; serialized as the field type serializes group values;
`null` for empty; `"OTHER_VALUES"` in the overflow row), and one numeric value per series under key
`field_{fid}_{aggregation_type}`. Keys are then converted to *human result names* (the schema's `metadata.result_name`/
display name) - the frontend uses `getResultPropertyName`; a fallback to the technical key exists. Without group by:
exactly one row with the aggregated values. Rules:
- order by configured sorts (SERIES sorts by raw aggregate, nulls first asc / last desc; GROUP_BY/PRIMARY sorts follow
  the field type's group-by ordering).
- at most `bucket_limit` buckets (min of service limit and server max): fetch limit+1; if exceeded keep limit-1 buckets
  and add one overflow bucket "OTHER_VALUES" aggregated over all remaining rows (rows with NULL group value must be
  correctly included/excluded). If the first sort is on a SERIES, re-sort results incl. the overflow row by that value.
- multi-value group fields (link row, multiple select, collaborators...): mode `complete` groups by the whole set,
  `individual` makes one bucket per selected option.
- group by row id: one bucket per row (labelled by primary field value).
- errors -> `ServiceImproperlyConfiguredDispatchException` with messages: no series defined; series field not set;
  aggregation type not set; field trashed; aggregation doesn't exist/incompatible; duplicate series; group-by field
  trashed / cannot be grouped; sort reference not allowed. Percentages/average-like aggregates computed against
  the bucket total.
- `only_record_id` in the dispatch context filters rows by their `id` string.
- `extract_properties`, `prepare_value_path`, `sanitize_result` (filter by allowed fields in human names) keep builder
  data-source formulas working (this service can also be used as a builder data source; same behaviour).

Import/export of the service: serialized keys `service_aggregation_series` (`{id, field_id, aggregation_type}`),
`service_aggregation_group_bys` (`{field_id, mode}`), `service_aggregation_sorts` (`{sort_on, reference, direction}`),
`bucket_limit`, plus table/view/filters. On import: field ids remapped through `id_mapping["database_fields"]`
(missing -> null); sort references have the numeric field id inside `field_{id}...` replaced by the remapped id and are
dropped if unmappable; series old->new ids recorded in `id_mapping["service_aggregation_series"]`. Series/group-bys/sorts
only created when the service has a table. For undo/redo, `export_prepared_values` returns series/group-bys/sorts
without row ids.

### 2.5 REST API
Mostly core. Endpoints used by charts (all existing in core, base `/api/dashboard/`):
| Method | Path | Notes |
|---|---|---|
| GET/POST | `/api/dashboard/{dashboard_id}/widgets/` | list/create; create body `type` = `chart` or `pie_chart`, plus title/description, optional `default_series_chart_type`, `series_config` |
| GET/PATCH/DELETE | `/api/dashboard/widgets/{widget_id}/` | PATCH accepts `series_config`, `default_series_chart_type` |
| PATCH | `/api/dashboard/widgets/layout/` (`/{dashboard_id}/widgets/layout/`) | grid layout |
| GET/PATCH | `/api/dashboard/{dashboard_id}/data-sources/`, `/api/dashboard/data-sources/{id}/` | PATCH body = service fields above (`table_id`, `view_id`, `aggregation_series`, `aggregation_group_bys`, `aggregation_sorts`, `bucket_limit`, filters). Update widget and data source in one frontend flow: after series change the frontend adds/updates `series_config` |
| POST | `/api/dashboard/data-sources/{id}/dispatch/` | returns the dispatch payload above (`{results:[...], has_next_page:false}`) |
| GET | `/api/dashboard/public/{slug}/` | public info (widgets + data sources with public serializers) |
| POST | `/api/dashboard/public/{slug}/auth/` | password -> `access_token` |
| POST | `/api/dashboard/public/{slug}/data-sources/{id}/dispatch/` | public dispatch |
| PATCH | `/api/dashboard/{dashboard_id}/premium/` (name `premium_dashboard_attributes`, premium api namespace `baserow_premium.api.dashboard`, included from `baserow_premium/api/urls.py` as `dashboard/`) | body `{show_logo: bool}` -> returns the polymorphic application response. 400 `ERROR_USER_NOT_IN_GROUP`, `ERROR_REQUEST_BODY_VALIDATION`, `ERROR_CANNOT_UPDATE_PREMIUM_ATTRIBUTES_ON_TEMPLATE` (workspace is a template); 404 `ERROR_DASHBOARD_DOES_NOT_EXIST`. Runs `UpdateDashboardSharingActionType` (undoable) with the supplied values. **[GATE-REMOVE]** the 402 `ERROR_FEATURE_NOT_AVAILABLE`. Simplest rebuild: keep this endpoint (frontend uses it) OR let core `PATCH /sharing/` accept `show_logo` - if you move it, update `services/dashboard.js` accordingly. Keep the endpoint path for API compatibility. |
Auth/permission for the premium endpoint: the action's `DashboardService.update_sharing` checks `UpdateApplicationOperationType` on the dashboard. A request for a non-existing dashboard => 404.

### 2.6 Permissions/operations
No new operations: widget CRUD uses core dashboard operations; sharing uses `UpdateApplicationOperationType`.

### 2.7 Signals / websocket
Reuse core: widget created/updated/deleted signals and `application_updated` (sent by `update_sharing`). No new events.
Widget update with `series_config` must be included in the broadcast widget payload (serializer field).

### 2.8 Trash/undo/action history
Widgets are trashable (core trash type); series configs are cascade-deleted/recreated with the widget on restore
as per core behaviour for the data source. Hide-logo change is covered by `UpdateDashboardSharingActionType`
(undoable; action description "Baserow logo shown"/"Baserow logo hidden").

### 2.9 Hide logo / no branding
- **Dashboard**: `Dashboard.show_logo` (core, default true). Premium endpoint above sets it. Public dashboard info and the
  password page info (`auth-info`: `{show_logo}`) already expose it; frontend hides the logo when false
  (`PublicDashboard.vue`, `publicDashboardAuth.vue`, and sets a page-level flag in `pages/publicDashboard.vue`).
- **Database public views/forms** `show_logo` + `PATCH /api/database/views/{id}/premium/` belong to the views spec, not here.
- **Published builder apps**: public builder response is extended by mixin `PremiumPublicBuilderSerializer`
  (subclass of `BuilderSerializer`, `ref_name = "PremiumPublicBuilderApplication"`) registered through
  `PremiumBuilderApplicationType.public_serializer_mixins = [PremiumPublicBuilderSerializer] + super()` (application type
  override of the core builder app type; the premium app registers it, replacing core's `builder` type registration - see
  `baserow_premium/builder/application_types.py`). It replaces `workspace` with a method field returning the workspace
  serialization plus `licenses: [license type ids]` (union of active instance-wide and workspace licenses), which the
  frontend uses for feature checks while anonymous. **[GATE-REMOVE]** In the rebuild there are no licenses: drop the
  mixin or return `licenses: []`; the public page code that builds `active_licenses` from `workspace.licenses` must
  tolerate absence (core `publicPage.vue` already does `|| []`).
- **Enterprise no-branding**: feature id `application_no_branding` (backend `BUILDER_NO_BRANDING`, frontend
  `BUILDER_NO_BRANDING`). The front-end `MadeWithBaserowBuilderPageDecoratorType` (type `made_with_baserow`, registry
  `builderPageDecorator`) applies the badge only when the workspace lacks the feature. Rebuild: all features on ->
  `isDecorationAllowed()` returns false always; simplest is to not register the decorator (and drop
  `MadeWithBaserowBuilderDecorator.vue`, paid-features modal wiring). Optionally keep a per-builder setting later;
  NOT required. The abuse-report link lives on the badge, so with no badge there is no builder abuse link (core abuse
  report endpoints unaffected).

### 2.10 Async jobs
None.

### 2.11 Migrations
- premium: models for ChartWidget, ChartSeriesConfig(+unique), PieChartWidget, PieChartSeriesConfig(+unique),
  LocalBaserowGroupedAggregateRows (+ bucket_limit), the three aggregation relation tables. New tables only.
  Group-by `mode` has `db_default`. Merge migrations if created on one branch.

---------------------------------------------------------------------------------------------------
## 3. Frontend

### 3.1 Registrations (premium `plugin.js`)
- `$registry.registerNamespace('groupedAggregation')` and `'chartFieldFormatting'`.
- `$registry.register('dashboardWidget', new ChartWidgetType(context))` and `PieChartWidgetType` (namespace
  `dashboardWidget` registered by core `web-frontend/modules/dashboard/plugin.js`; base class
  `DataSourceWidgetType` in `@baserow/modules/dashboard/widgetTypes`).
- `$registry.register('service', new LocalBaserowGroupedAggregateRowsServiceType(context))` (base
  `DataSourceLocalBaserowTableServiceType`).
- `groupedAggregation` types (wrap each view aggregation type of core, e.g. `MinViewAggregationType`, ...: min, max,
  sum, average, median, std_dev, variance, count, empty_count, not_empty_count, checked/not_checked, percentages,
  unique_count - mirror backend registry ids; each has `getName()`).
- `chartFieldFormatting` types: `single_select` (maps option id/object to option value; falls back to raw), `multiple_select`
  (joins options with ", "; empty -> "Empty").
- Plugin also registers dashboard share option component `PremiumDashboardShareOptions` (see 3.5).
- **[GATE-REMOVE]**: `isAvailable` (PREMIUM), `getDeactivatedModal`, paid-feature entries (`ChartPaidFeature`,
  `GroupedAggregateRowsDataSourcePaidFeature`), `isDeactivatedReason` on service type.

### 3.2 Widget types (`dashboard/widgetTypes.js`)
`ChartWidgetType` (type `chart`, initialGridSize 6x9, name `chartWidget.name`) and `PieChartWidgetType` (type `pie_chart`,
3x9). `variations` list for the creation UI: name, description, image, `params: {default_series_chart_type}`,
`dropdownIcon` (`baserow-icon-bar-chart`, `-line-chart`, `-pie-chart`, `-donut-chart`). Provide four small SVG
illustrations. `dataSourceUpdated(widget, data)`: if the data source has series without a `series_config` entry, update
the widget adding configs `{series_id, series_chart_type: widget.default_series_chart_type}` (via store action
`dashboardApplication/updateWidget` with `values`/`originalValues`).
Components: `ChartWidget.vue` (view), `ChartWidgetSettings.vue` / `PieChartWidgetSettings.vue` (settings sidebar).

### 3.3 Components
- **`components/Chart.vue`** (reused by enterprise `ABChart.vue` - keep the public contract): props `data` (Chart.js
  data object `{labels, datasets}`, default `{datasets: []}`), `options` (Chart.js options, deep-merged over defaults);
  emits `rendered` (after render, via requestAnimationFrame). Client-only render. Registers Chart.js pieces: Arc, Line,
  Bar, Point elements, Bar/Doughnut/Line/Pie controllers, Category/Linear scales, Legend, Title, Tooltip. Uses
  `vue-chartjs` `Bar` for bar/line (mixed) and `Pie` when the first dataset's `type` is `pie` or `doughnut`
  (types lower-cased through `utils/chart.js::convertChartJsType`). Empty datasets -> a "no data" placeholder with
  dashed lines (class names `chart__no-data*`). Non-responsive with a ResizeObserver on the container resizing the
  chart. Defaults: legend bottom/start with circle point style; tooltip dark bg `#202128`; bars top-rounded radius 4,
  colour `#5190ef`; x tick labels truncated with an ellipsis based on available width (min 4, max 25 chars); pie legends
  with several datasets are labelled [msg: label combining a series label and a dataset label].
- **`dashboard/chartData.js::getDashboardChartData({dataSource, dataSourceData, seriesConfig, $registry, $t})`** builds
  the Chart.js data from dispatch results:
  - no results -> `{datasets: []}`.
  - dataset `type` = lower-cased `series_chart_type` of the series config (default `bar`); dataset `label` =
    [msg: label combining field name and aggregation name]; values from each result row (human result name, fallback technical key).
  - with group by: labels = per row group value formatted: `OTHER_VALUES` -> "Other"; null/undefined/empty-for-grouping ->
    "Empty"; `chartFieldFormatting` type if registered; link row / multiple collaborators -> record name; booleans ->
    "true"/"false"; otherwise value. If the row has no group value (group by row id) use the primary field.
  - without group by: bar/line -> single label `''` with one dataset per series; pie/doughnut -> labels = series labels,
    one dataset with `data` = series values, per-slice colours.
  - colours: line/bar use per-series colours (custom `series_color` -> same colour for background/border/hover; else
    automatic base palette by series index, `getBaseColors()` from `@baserow/modules/core/utils/colors`). Pie/doughnut
    (first series type pie/doughnut) colour each *slice*: automatic palette arrays per series index (a 10-colour
    ordering of `colorPalette` shades); with custom colour, slices are alternating darker/lighter shades of the base
    colour (progressive blend towards black/white up to 65%), first slice is the exact colour.
- `ChartWidget.vue` shows nothing until the data source and its dispatch data are in the store
  (`dashboardApplication/getDataSourceById`, `getDataForDataSource`); hides the chart (spinner) until `rendered`.
- **Settings UI** (`GroupedAggregateRowsDataSourceForm`, `AggregationSeriesForm`, `AggregationGroupByForm`,
  `AggregationSortByForm`, `LocalBaserowGroupedAggregateRowsForm`): table/view dropdowns, filters (reuse core),
  series list with "Add series" (max from server config; new series appended empty and saved first so it gets an id,
  then series_config created), per series: field dropdown, summary (aggregation) dropdown limited to compatible
  aggregations, chart type dropdown (variations of the widget type), colour picker with "Use automatic color"; delete
  series; group by dropdown (None / Row Id / fields that can be grouped) + mode dropdown for multi-value fields
  ("Complete selection"/"Each selected option"), "Maximum buckets" number input with help; sort by (series, group-by,
  None; ascending/descending). Widget-level changes emit `widget-values-changed` -> `dashboardApplication/updateWidget`;
  data-source changes -> `dashboardApplication/updateDataSource` (errors via `notifyIf(error,'dashboard')`; on failure the form resets).
  Changing the widget's chart type must restyle series (set each series_config type) - see tools in 4.
- `LocalBaserowGroupedAggregateRowsServiceType` frontend: type `local_baserow_grouped_aggregate_rows`, name
  [msg: label: group and summarize rows], icon `iconoir-stats-report`, returns list, no pagination, id property `id` (string),
  `getRecordNameFromId` maps `OTHER_VALUES` (optionally with " (n)") to "Other", `getResultPropertyName` maps technical
  property names to result keys via schema metadata, error messages: table not selected, no series, incomplete series,
  trashed field, filter in error. `beforeUpdate`: when table changes clear filters/series/group bys/sorts. Order 40.

### 3.4 Store
Core `dashboardApplication` store (modules/dashboard) already holds widgets/data sources/data per data source; widgets
carry `series_config`. Public dashboards use the same components with `storePrefix`. No new stores.

### 3.5 Share option component
`components/dashboard/PremiumDashboardShareOptions.vue`: a small switch labelled [msg: setting label: hide the Baserow logo on shared dashboards]
(with the Baserow icon) bound to `!dashboard.show_logo`; on toggle it optimistically emits `update-dashboard
{show_logo: !checked}` and calls `PATCH /dashboard/{id}/premium/` (`services/dashboard.js`); on error rolls back and
`notifyIf(error,'application')`. **[GATE-REMOVE]** lock icon, disabled state, "deactivated" tooltip and paid-features
modal. Rendered inside core `ShareDashboardLink.vue` (core already handles `show_logo` in the sharing util).
Core already hides the logo on `PublicDashboard.vue` / `publicDashboardAuth.vue`.

### 3.6 i18n (English only)
premium `en.json`: `premiumDashboardShareOptions.hideLogo` = [msg: setting label: hide the Baserow logo on shared dashboards];
`chart`: true="true", false="false", other="Other", empty="Empty";
`groupedAggregateRowsDataSourceForm`: series="Series", addSeries="Add series", data="Data", sourceFieldLabel="Source",
viewFieldLabel="View", notSelected="Not selected";
`localBaserowGroupedAggregateRowsForm`: series="Series", addSeries="Add series";
`aggregationSeriesForm`: aggregationFieldLabel="Field", aggregationTypeLabel="Summary", deleteSeries="Delete series",
chartType="Chart type", seriesColor="Color", automaticColor="Use automatic color", barChart="Bar", lineChart="Line",
pieChart="Pie", doughnutChart="Doughnut";
`aggregationGroupByForm`: groupByFieldLabel="Group by", groupByNone="None", groupByRowId="Row Id",
groupedByField="Grouped by {field}", bucketLimit="Maximum buckets", bucketLimitHelp="Includes the Other bucket. Leave
empty to use the server maximum ({max}).", modeLabel="Group multiple selections", completeSelection="Complete
selection", eachOption="Each selected option";
`aggregationSortByForm`: sortByFieldLabel="Sort by", none="None", ascending="Ascending", descending="Descending";
`serviceType`: localBaserowGroupedAggregateRows=[msg: label: group and summarize rows], localBaserowGroupedAggregateRowsDescription=
[msg: description: groups rows of a table and computes summaries per group], errorNoAggregationSeriesDefined=[msg: error: no summary series defined],
errorIncompleteAggregationSeries=[msg: error: some summary series are not fully configured], errorTrashedAggregationField="At least one
configured field has been trashed.";
`chartWidget`: name="Chart", bar="Bar chart", barDescription=[msg: description: compares values as bars], line="Line chart",
lineDescription=[msg: description: shows value changes as a line]; `pieChartWidget`: name="Pie chart", pie="Pie chart",
pieDescription=[msg: description: shows each value's share of the whole], doughnut="Doughnut chart", doughnutDescription="A pie chart
with a hole in the middle". (These two groups were in the enterprise locale file originally; put them with premium.)
Existing `serviceType.errorNoTableSelected`, `errorFilterInError` are core keys.

---------------------------------------------------------------------------------------------------
## 4. MCP / assistant tool surface

The shared dashboard tool layer is already in core (`list_widgets`, `get_widget_data`, `create_widgets`,
`update_widgets`, `delete_widgets` in `baserow.contrib.dashboard.tools.widgets`; MCP wrappers `ListWidgetsMcpTool`,
`GetWidgetDataMcpTool`, `CreateWidgetsMcpTool`, `UpdateWidgetsMcpTool`, `DeleteWidgetsMcpTool` in
`baserow.contrib.dashboard.mcp.widgets.tools`; enterprise assistant wraps them in `assistant/tools/dashboard`). The
feature only needs to add two `WidgetToolType`s, registered in `widget_tool_type_registry`:

`ChartWidgetToolType` (`type="chart"`) and `PieChartWidgetToolType` (`type="pie_chart"`, subclass):
- Create model (pydantic, `extra="forbid"`): `type` literal, `title`, `description`(default ""), `table_id`, `view_id`
  (null), `series` (min 1: items `{field_id:int, aggregation_type:str}`), `group_by_field_id` (int|null; null = no
  categories), `chart_type` (`BAR|LINE` for chart, `PIE|DOUGHNUT` for pie; null -> BAR / PIE).
- Update fields: `series`, `group_by_field_id` (clearable "to show a chart without categories"), `chart_type` (any of
  BAR/LINE/PIE/DOUGHNUT but must belong to the widget's type, else validation error "A chart is drawn as BAR or LINE; use
  a pie_chart for PIE or DOUGHNUT." and vice-versa).
- `describe()` returns `series` (list `{field_id, aggregation_type}`), `group_by_field_id`, `group_by_row_id` (bool: group by
  exists with null field), `chart_type` (= default_series_chart_type).
- data-source keys: `series`, `group_by_field_id`, `group_by_row_id`. Mapping to the service: `series` -> `service_aggregation_series`
  (series ids preserved by matching identical (field, aggregation) pairs first, then leftover existing ids in order so
  restyling/colour survives a field change), `group_by_*` -> `service_aggregation_group_bys` (`[{field_id}]` or `[]`);
  setting `group_by_field_id` resets `group_by_row_id` false.
- Chart type update: if given type differs from current default, or any series is drawn in another type, set
  `default_series_chart_type` and then re-sync `series_config` with restyle (all series take the new type);
  changing series also re-syncs `series_config` (new series get a config). Aggregations are validated against the
  service's aggregation registry (`aggregation_registry` attribute on the service type): an unfitting aggregation
  returns a message [msg: error: aggregation unsupported on the named field; lists the aggregations that do fit (sorted)]
- `get_widget_data` for charts returns `{results: [...]}` as the dispatch gives (numbers as strings), with
  `configured:false, problem` when improperly configured.
MCP parity operations expected: list/create/update/delete bar, line, pie, doughnut charts; read their data; change series,
grouping, chart type. (Series colour, per-series chart type and sorts/bucket limit are UI-only unless you extend the tool
models - recommended but optional: add `sorts` and `bucket_limit`.) Hide-logo toggle is not an assistant/MCP tool in the
original; add `update_dashboard` option `show_logo` if MCP parity is desired (core `update_dashboard` tool exists).

---------------------------------------------------------------------------------------------------
## 5. Edge cases, validation, errors, limits
- Series max default 3; buckets max default 10 (incl. "Other"); group-by max 1.
- Duplicate series pair rejected; empty series allowed while editing; dispatch rejects incomplete series.
- Trashed series/group-by fields: serializer `trashed:true`; dispatch raises configured-error; frontend shows
  [msg: error: a field used by this configuration is trashed]
- Deleting a field removes series/group-by/sort rows (FK CASCADE); series_config rows cascade from series.
- series_color: 3/6/8 digit hex, null allowed. Unknown `series_chart_type` for the widget type -> 400 `ERROR_REQUEST_BODY_VALIDATION`.
- `series_config` with a `series_id` of another data source -> `WidgetImproperlyConfigured` (core maps to its widget error code).
- Widgets in template workspaces: hide-logo update refused with `ERROR_CANNOT_UPDATE_PREMIUM_ATTRIBUTES_ON_TEMPLATE`.
- Public dashboards: dispatch uses public context (public field serialization); password-protected dashboards need token.
- Group value `null` => label "Empty"; booleans => "true"/"false"; pie without group by treats each series as a slice.
- Line charts/pie with negative or null values: render as returned (no extra validation).
- Unique `series` constraint: a series can only have one config per widget type table.

## 6. Test checklist
Backend: widget create/update/delete for chart and pie (data source auto-created/deleted, name uniqueness), series_config
CRUD incl. invalid/duplicate series ids, colour regex, defaults; widget serialization shape; import/export round trip
(series ids, data source ids remapped; colour preserved); service: series/group-by/sort validation (all error codes),
update semantics (ids kept, order, pruning of sorts, table change reset), dispatch (no group by, group by text/number/
boolean/date/single select/link row/multiple select complete+individual, row id, other-bucket overflow incl. NULL
group, sort by series/group, filters, view filters, only_record_id, percentage aggregations, trashed fields, incompatible
aggregations), public serializer limits, settings env parsing (max series/buckets, invalid buckets), premium endpoint
`PATCH /api/dashboard/{id}/premium/` (success, template workspace, not-in-workspace, 404, undo/redo), tool types (create
chart/pie, update series preserving styles, chart type mismatch error, clear group by, get data).
Frontend: `getDashboardChartData` (grouping, no-grouping, pie colours, custom colour shades, Other/Empty labels,
formatting types), Chart.vue (bar vs pie component choice, empty state, `rendered` event, option merge), ChartWidget,
widget settings forms (series add/delete, chart type per series, colour, group by, sort, bucket limit), widget type
variations/`dataSourceUpdated`, PremiumDashboardShareOptions (toggle, rollback on error), service type error messages,
chart field formatting types.

## 7. Dependencies / core hooks that may NOT exist yet
- Core aggregation types needed by grouped registry (checked, not_checked, empty/not_empty/checked/not_checked percentage,
  unique_count, median) in `baserow.contrib.database.fields.field_aggregations`; also methods used by dispatch
  (`_get_aggregation_dict(..., include_agg_type=True)`, `_compute_final_aggregation`, `field_is_compatible`,
  `get_result_schema`) and field-type hooks `get_group_by_expression`, `get_group_by_order`,
  `get_individual_group_by_sort_expression`, `get_group_by_response_serializer_field`, `check_can_group_by`,
  `get_query_value_serializer`, `serialize_public_field`. Verify they exist in core; add if missing.
- `baserow.core.services` hooks used: `ServiceType.is_deactivated` may be dropped; `public_serializer_field_names/overrides`,
  `get_public_context_data`, `generate_public_schema`, `sanitize_result`, `extract_properties`.
- The enterprise builder graph element imports `ChartSeriesChartType` from `baserow_premium.charts` and `Chart.vue` from
  `@baserow_premium/components/Chart` - keep module paths (or update the graph spec consistently). Since premium and
  enterprise are both being rebuilt, no core import of premium is needed.
- Builder public serializer: if the licenses mixin is dropped, nothing else needed.
- Frontend `$hasFeature` calls must be removed in chart/share option code.
- Chart.js + `vue-chartjs` npm deps in premium web-frontend package.json.

## 8. Size & order
Backend (~L): 1) models+migrations+charts.py, 2) aggregation registry + service type (largest: dispatch, validation,
import/export, schema), 3) widget types + serializers + series config sync, 4) premium dashboard endpoint, 5) tool types,
6) settings/env + docs. Frontend (~L): 1) Chart.vue + chartData.js + utils, 2) service type + groupedAggregation types +
chartFieldFormatting, 3) data-source/series/group-by/sort forms, 4) widget types/components/settings, 5) share option,
6) locales; enterprise: remove branding decorator. Suggested order: backend 1-3, frontend 1-4 (can parallelise),
then endpoint/share option, tools, tests.
