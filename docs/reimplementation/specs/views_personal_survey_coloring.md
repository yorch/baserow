# Spec: personal views, form survey mode, row coloring (+ restricted view ownership)

All three are plug-ins into MIT core registries; no new REST endpoints, no new tables, no new
migrations are needed (all persistence already lives in core: `View.ownership_type`,
`View.owned_by`, `FormView.mode`, `ViewDecoration`). The original gated each feature on a
"PREMIUM" licence feature (and restricted views on "RBAC"); in the rebuild NOTHING is gated:
every `isDeactivated` is false, no `LicenseHandler`, no paid-features modal, no "available in
the premium version" text, no `PremiumFeatures`/`EnterpriseFeatures` checks.

## 1. Summary and user stories
- Any user with at least the lowest role allowed (setting below) can create a PERSONAL view: a
  view only they see and use; others never see it (list, order, websocket, realtime).
  They can switch one of their views collaborative<->personal from the view context menu.
- A builder/admin can create a form view in SURVEY mode (one question per screen) for public
  visitors; form mode is a per-view setting (`mode`: `form` | `survey`).
- A user can colour rows in grid, gallery, kanban, calendar and timeline views (one "left
  border" and/or one "background" decoration per view) from either a single-select field or an
  ordered list of conditional colours.
- (Enterprise, same extension surface) RESTRICTED ownership type: a shared view whose filters
  are forcibly applied to users who cannot edit filters, so they only see part of the rows.

## 2. Backend

### 2.1 Core extension points (already in MIT core; read them)
- `baserow.contrib.database.views.registries`: `ViewOwnershipType` (base class, hook list
  below), `view_ownership_type_registry` (`ViewOwnershipTypeRegistry`, name
  `view_ownership_type`, has `prepare_views_of_different_types_for_user`), `DecoratorType`,
  `decorator_type_registry`, `DecoratorValueProviderType` (needs
  `value_provider_conf_serializer_class`, `compatible_decorator_types`),
  `decorator_value_provider_type_registry`, `FormViewModeType`, `form_view_mode_registry`
  (`FormViewModeRegistry`; `get_default_type`/`get_default_choice`/`get_choices`).
- Core already registers `CollaborativeViewOwnershipType` (type `collaborative`,
  `baserow.contrib.database.views.view_ownership_types`) and `FormViewModeTypeForm`
  (type `form`, `views/form_view_mode_types.py`), in `baserow/contrib/database/apps.py` ready().
- `baserow.core.registries`: `PermissionManagerType`, `permission_manager_type_registry`,
  `object_scope_type_registry`, `WorkspaceFilterDecision`.
- Settings `PERMISSION_MANAGERS` (backend/src/baserow/config/settings/base.py): list already
  contains `"view_ownership"` right after `"workspace_role_availability"` and BEFORE `"core"`
  (so it runs before role/basic managers); base.py currently removes it when `baserow_premium`
  is not in INSTALLED_APPS -> the rebuild must keep it always on (drop that removal / ensure the
  manager is registered by the app that replaces premium).
- Operations (in `baserow.contrib.database.views.operations`, all exist):
  `CreateAndUsePersonalViewOperationType` ("database.table.create_and_use_personal_view",
  table scope), `CreateViewDecorationOperationType` ("...view.create_decoration"),
  `ListViewDecorationOperationType` ("...view.list_decoration"), `Read/Update/DeleteViewDecoration`
  ("...view.decoration.read|update|delete"), `UpdateViewSlugOperationType`
  ("...view.update_slug"), `UpdateViewPublicOperationType` ("...view.update_public"),
  `ListViewsOperationType`, `ReadViewsOrderOperationType`, `CreateViewOperationType`,
  `CreatePublicViewOperationType`, `UpdateViewOperationType`, etc.
- Core handler call sites (read them in `views/handler.py`): `create_view` looks up
  `ownership_type` kwarg (default `collaborative`), rejects incompatible view types
  (`is_compatible_with_view_type` -> `ViewOwnershipTypeNotCompatibleWithViewType`), checks
  `get_operation_to_check_to_create_view()` on the TABLE, then calls `view_created(user, view,
  workspace)`; `update_view` calls `change_ownership_type(user, view)` when `ownership_type`
  changes (base raises `PermissionDenied`); `order_views`/`get_views_order` filter with
  `ListViewsOperationType` per ownership type; `before_public_view_accessed`,
  `enforce_apply_filters`, `get_hidden_field_ids_for_user`, `can_modify_rows`,
  `should_broadcast_signal_to` (ws/views/signals.py), `get_trashed_item_owner`
  (trash/trash_types.py), `can_import_view` (import), `before_form_view_submitted`
  (api/views/form/views.py), `prepare_views_for_user` (api serializers),
  `enhance_list_fields_queryset`, `get_users_to_notify_for_row_comment`, flag
  `can_be_used_by_integrations` (local baserow integration service types) and
  `default_values_authorized_when_configured`.
  Decoration hooks: `create_decoration`/`update_decoration` call
  `before_create_decoration(view,user)` / `before_update_decoration(decoration,user)` on both
  decorator type and value provider type, then `decorator_is_compatible`; field-delete/type
  change call `after_field_delete(field)` / `after_fields_type_change(fields)` on every value
  provider (views/signals.py + handler ~L1858); import/duplicate call
  `set_import_serialized_value(value, id_mapping, fields_by_id)`.
  Form: `FormViewType.before_view_create/before_view_update` call
  `form_view_mode_registry.get(mode).before_form_create(values, table, user)` /
  `before_form_update(values, view, user)`.
- Core API surface already present (no new endpoints): `GET/POST /api/database/views/table/{table_id}/`
  (create body has `ownership_type`; response has `ownership_type`, `owned_by_id`),
  `PATCH /api/database/views/{view_id}/` (body `ownership_type` to switch),
  `POST /api/database/views/table/{table_id}/order/` (body `view_ids`; order is per ownership
  type of first id), `GET/POST /api/database/views/{view_id}/decorations/`,
  `PATCH/DELETE /api/database/views/decoration/{id}/`, form `PATCH` with `mode`.
  Errors: `ERROR_VIEW_OWNERSHIP_TYPE_DOES_NOT_EXIST` (404),
  `ERROR_VIEW_OWNERSHIP_TYPE_INCOMPATIBLE_WITH_VIEW_TYPE` (400),
  `ERROR_VIEW_DECORATION_NOT_SUPPORTED`, `ERROR_VIEW_DECORATION_VALUE_PROVIDER_NOT_COMPATIBLE`,
  `ERROR_VIEW_DOES_NOT_EXIST`, `ERROR_NO_PERMISSION_TO_PUBLICLY_SHARED_FORM`.

### 2.2 PersonalViewOwnershipType (type id `personal`; constant `OWNERSHIP_TYPE_PERSONAL = "personal"` must be importable from the views models module of the replacement app)
Subclass of `ViewOwnershipType`, registered in `view_ownership_type_registry`.
- `can_be_used_by_integrations = False` (personal views cannot be used by integration services).
- `get_operation_to_check_to_create_view()` -> `CreateAndUsePersonalViewOperationType` (table-level).
- `view_created`: only human users may create (non-human actor -> `PermissionDenied`).
- `change_ownership_type(user, view)`: non-human -> PermissionDenied; else set
  `ownership_type="personal"` and `owned_by=user`, return view. (Collaborative's own
  `change_ownership_type`, in core, re-checks UpdateView permission and sets owner.)
- `should_broadcast_signal_to(view)`: if `owned_by` None -> `("", None)`; else `("users",
  [owned_by_id])` so view websocket events (created/updated/deleted...) go only to the owner.
- `get_trashed_item_owner(view)` -> `view.owned_by` (only owner sees it in trash).
- `can_import_view(serialized, id_mapping)`: true only if `serialized["owned_by"]` (an email)
  maps via `id_mapping["owned_by"]` to a human user.
- `before_form_view_submitted(form, request)`: re-check that `form.owned_by` still has
  `CreateRowDatabaseTableOperationType` on the table (raises PermissionDenied otherwise) so a
  personal form of a demoted user stops accepting submissions.
- `before_public_view_accessed(view)`: if owner no longer has `CreatePublicViewOperationType`
  on the table, raise `ViewDoesNotExist` (public link dies).
- Cleanup: on `user_deleted` signal (pre-delete of the user) delete all views with
  ownership_type personal owned by that user (`View.objects.filter(...).delete()`); wire this in
  app ready().
- Default of other hooks unchanged (compatible with all view types incl. form).

### 2.3 ViewOwnershipPermissionManagerType (type id `view_ownership`)
Registered via `permission_manager_type_registry.register(...)`; supports every actor type
(`actor_is_supported` -> True, because it must also deny non-humans on personal views).
`get_permissions_object(actor, workspace)` returns `{}` (non-None so the frontend manager
runs). Behaviour of `check_multiple_permissions(checks, workspace, include_trash)`, per check
(actor, operation, context):
- Ignore (no verdict) if operation not in the handled set, no workspace, or no context.
- Resolve the view by `object_scope_type_registry.get_parent(context, at_scope_type=
  object_scope_type_registry.get("database_view"))`.
- Non-human actor: personal view -> `PermissionDenied([msg: error: personal views are for their owner only])`;
  non-personal -> no verdict.
- Human actor, view is personal:
  - owner != actor -> `PermissionDenied([msg: error: user does not own this personal view])`.
  - operation in ALLOWED_ON_OWN list -> verdict = the result of re-checking
    `CreateAndUsePersonalViewOperationType` on `view.table` for that actor (i.e. owner may
    do the "safe" operations on their own personal view if the underlying role still lets them
    create/use personal views; this is how viewers get sort/filter/etc on own personal views).
  - operation in the UNDERLYING-ONLY list -> no verdict (lower managers decide, so the actor
    needs the normal permission, e.g. public sharing needs builder).
- Human actor, view not personal -> no verdict.
Operation lists (exact operation types):
ALLOWED_ON_OWN: create/read/update/delete view sort; update view field options; read/update
default values; read/update/delete view; can_receive_notification_on_submit_form_view; duplicate;
create/read/update/delete/list filter; create/read/update/delete group_by; prioritize sortings
and group_bys; restore view; read/list aggregations; list sort; list group_by; read field
options; create/read/update/delete filter group; create/update/delete decoration; read view row;
read adjacent view row; list view rows; read/create/update/delete/restore view row comment(s);
create/update/move/delete/restore view row; list view fields.
UNDERLYING-ONLY: update_slug, update_public, list_decoration, create_decoration,
read_decoration, update_decoration, delete_decoration (note create/update/delete decoration
appear in BOTH lists in the original; the ALLOWED_ON_OWN branch wins first, so personal-view
owners may manage decorations whenever they may create personal views).
`ListViewsOperationType` / `ReadViewsOrderOperationType` are handled via queryset filtering,
not check.
`filter_queryset(actor, operation, queryset, workspace)` delegates to
`filter_queryset_for_workspaces(actor, operation, queryset, [workspace])` (no workspace ->
unfiltered). `filter_queryset_for_workspaces` only acts for `ListViewsOperationType`; result per
workspace is a `WorkspaceFilterDecision(q=...)`:
 - non-human: exclude all personal views (`~Q(ownership_type="personal")`).
 - human: `~personal | (personal & owned_by=actor & table in allowed_tables)` where
   `allowed_tables` = `CoreHandler().filter_queryset_for_workspaces(actor,
   CreateAndUsePersonalViewOperationType.type, Table.objects.filter(database__workspace__in=
   workspaces), workspaces)` (resolved once for all workspaces for performance). So a user
   demoted below the lowest allowed role stops seeing their personal views.
Ordering: runs before `core`, so a denial here (other users' personal view) is final.

### 2.4 Enterprise interplay / role integration
- Setting `BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED` (core base.py, default `"viewer"`,
  upper-cased; test settings force `"VIEWER"`): the enterprise role system appends
  `CreateAndUsePersonalViewOperationType` to that role's operation list in
  `baserow_enterprise/role/default_roles.py` (`default_roles[<role uid>]`), and the roles
  at/above it inherit it (the `default_roles` dict order VIEWER<COMMENTER<EDITOR<BUILDER<ADMIN
  via role lists; builder/admin already include it explicitly). Invalid value -> raise
  `ImproperlyConfigured` at import time listing valid role uids. Without enterprise roles
  (basic permission manager) every workspace member may create personal views.
- Role permission manager (`RolePermissionManagerType`) is a LATER manager; the view_ownership
  manager swaps the checked operation to `CreateAndUsePersonalViewOperationType`, which the
  role manager then evaluates on the table scope. Nothing else needed from it.
- `RestrictedViewOwnershipType` (type id `restricted`, `default_values_authorized_when_configured
  = True`), registered in enterprise app ready():
  - `is_compatible_with_view_type`: all view types except `form`.
  - `change_ownership_type`: always `PermissionDenied` (cannot switch to/from restricted).
  - `view_created`: nothing to gate (RBAC gating removed).
  - `enforce_apply_filters(user, view)`: True if user is not None and lacks
    `CreateViewFilterOperationType` on the view (so editors/viewers always get view filters
    applied server-side and can't see unfiltered rows).
  - `get_hidden_field_ids_for_user(user, view)`: empty if user None or has
    `UpdateViewFieldOptionsOperationType` on the view; otherwise the view type's
    `get_hidden_fields(view.specific)`. `enhance_list_fields_queryset` excludes those ids.
  - `prepare_views_for_user(user, views, includes)`: bulk-checks (via
    `CoreHandler().check_multiple_permissions` with `PermissionCheck`) filter-create,
    update-field-options and read-default-values permissions per view; when user cannot create
    filters, blank the prefetched `viewfilter_set` and `filter_groups`; when cannot update field
    options, compute hidden field ids and strip sorts/group-bys referencing them (only if
    "sortings"/"group_bys" in `includes`) and strip all decorations ("decorations" in
    includes); default values: full for field-options editors, only visible fields for those
    with `ReadViewDefaultValuesOperationType`, none otherwise. `includes=None` means everything.
    No-op if user None or empty list.
  - `can_modify_rows(view, row_ids)`: True when no ids; else all ids must be inside the
    view's filtered queryset.
  - `get_users_to_notify_for_row_comment(table,row_id,users)`: users who may read view row
    comments (`ReadViewRowCommentsOperationType`) on any restricted view of the table that
    currently shows the row (use `FilteredViewRowChecker`).
  - Enterprise realtime: separate ws page `restricted_view` (params `restricted_view_id`,
    `table_id`) that only accepts views of ownership `restricted`; view/field/row events for
    restricted views are broadcast through it (see enterprise ws/restricted_view/*); role
    handler special-cases restricted views when computing scope roles.

### 2.5 Form survey mode (`FormViewModeTypeSurvey`, type id `survey`)
Registered in `form_view_mode_registry`. Both hooks are no-ops in the rebuild (originally
licence checks): `before_form_create(values, table, user)` and
`before_form_update(values, view, user)`. Model field `FormView.mode` (TextField max 64, choices
from registry, default = first registered = `form`) already exists. Valid values: `form`,
`survey`; an unknown value fails serializer/registry lookup. Public form submission API is
identical to `form` mode (mode only changes presentation).

### 2.6 Row colouring
- Decorator types (subclass `DecoratorType`; hooks no-op in rebuild): `left_border_color`,
  `background_color`; registered in `decorator_type_registry`.
- Value provider types (subclass `DecoratorValueProviderType`; before_* hooks no-op),
  registered in `decorator_value_provider_type_registry`. Both are compatible with
  `left_border_color` and `background_color` (`compatible_decorator_types`).
  1. `single_select_color`: `value_provider_conf = {"field_id": int|null}` (serializer
     `SelectColorValueProviderConfSerializer`, `field_id` IntegerField allow_null). Import:
     replace `field_id` via `id_mapping["database_fields"]` (unknown -> null). On field delete
     -> set `field_id` null on matching decorations of that table's views (via
     `ViewHandler.update_decoration`). On field type change to non-single-select -> set null.
  2. `conditional_color`: `value_provider_conf = {"colors": [Color,...]}` (serializer
     `ConditionalColorValueProviderConfColorsSerializer`). Color: `id` str, `color` str (palette
     name e.g. "red"), `operator` "AND"|"OR" (default AND), `filters` list (may be empty =
     always matches), optional `filter_groups`. Filter: `id` str, `field` int|null, `type`
     (a `view_filter_type_registry` type)|null, `value` str (default "", null->""), `group`
     str|null. Filter group: `id` str, `filter_type` AND|OR (default AND), `parent_group`
     str|null. Validation per color: every group's `parent_group` must reference an earlier
     group id (or null) else [msg: error: filter group points at a missing parent group]; every
     filter `group` must exist else [msg: error: filter points at a missing group].
     Import: for each color ensure `id` (generate uuid if missing, templates lack it); map each
     filter `field` via `id_mapping["database_fields"]`; convert filter value with
     `view_filter_type_registry.get(type).set_import_serialized_value(value, id_mapping,
     new_field)`; filters whose conversion raises are dropped with a warning.
     On field delete: remove filters on that field, then drop filter_groups no longer
     referenced by any remaining filter. On field type change: remove filters whose filter type
     is not `field_is_compatible` with the new field type (same group cleanup). Persist only if
     modified.
  The create/update decoration serializers (core) already enforce `value_provider_conf` with
  the provider-specific serializer via `serializer_field_overrides`.
- Decorations are removed from API output for restricted-view users who cannot update field
  options (see 2.4). Decorations supported only by view types with `can_decorate` (grid,
  gallery, kanban, calendar, timeline).

### 2.7 Undo/trash/export/migrations
- No new actions needed; ownership change goes through core `UpdateViewActionType`; view order
  via `OrderViewsActionType`. Trashed personal views visible only to owner.
- Export/import: `owned_by` email is serialized by core; personal view import allowed only if
  owner maps to a human user.
- Migrations: none (all columns pre-exist). If the replacement app is new, it must not alter
  these core tables.

## 3. Frontend (Nuxt/Vue 3; module paths are the replacement of baserow_premium/baserow_enterprise)
Core registries/namespaces (registered in web-frontend/modules/database/plugin.js):
`$registry.registerNamespace('viewDecorator' | 'decoratorValueProvider' | 'viewOwnershipType'
| 'formViewMode')`; permission managers via `$registry.register('permissionManager', ...)`.
Base classes: `@baserow/modules/database/viewDecorators` `ViewDecoratorType`,
`.../decoratorValueProviders` `DecoratorValueProviderType`, `.../viewOwnershipTypes`
`ViewOwnershipType` (+ `CollaborativeViewOwnershipType`), `.../formViewModeTypes`
`FormViewModeType` (+ `FormViewFormModeType`), `@baserow/modules/core/permissionManagerTypes`
`PermissionManagerType`, `@baserow/modules/core/registry` `Registerable`. Consumers in core:
ViewContext.vue/ViewsContext.vue/ViewForm.vue/CopyViewConfigurationModal.vue (iterate
`viewOwnershipType`; list sort by `getListViewTypeSort`), ViewDecoratorContext /
DecoratorValueProviderList (`getOrderedList('decoratorValueProvider')`), `mixins/viewDecoration.js`
(computes per-row decoration via `getPlace`, provider `getValue`), FormViewModeContext /
FormViewPreview / FormViewSidebar (`formViewMode`).

### 3.1 Personal ownership type (`PersonalViewOwnershipType`, type `personal`)
`$registry.register('viewOwnershipType', new PersonalViewOwnershipType(context))`.
Methods: `getName` "Personal"; `getDescription` [msg: help text: only you can see this view]; `getFeatureName`
"Personal views"; `getIconClass` `iconoir-user`; `isDeactivated` false (nothing gated);
`getListViewTypeSort` 40 (collaborative uses default 50, restricted 30);
`getChangeOwnershipTypeMenuItemComponent` -> `ViewOwnershipMenuLink`;
`userCanTryCreate(table, workspaceId)` -> `$hasPermission('database.table.create_and_use_personal_view', table, workspaceId)`.
`ViewOwnershipMenuLink` (li.context__menu-item in the view context menu; props `view`,
`database`): only for views whose ownership is collaborative or personal; label "To personal"
(`viewContext.toPersonal`) for collaborative, "To collaborative" (`viewContext.toCollaborative`)
for personal; click dispatches store action `view/update` with `{view, values:{ownership_type:
target}}` and `notifyIf(error,'view')` on failure. Visibility = `$hasPermission('database.table.view.update', ctx, workspaceId)`, where ctx is the view, except for personal->collab where ctx is a copy with `ownership_type` = target and `owned_by_id: null` (so the view_ownership manager passes through and role decides).
`ViewOwnershipPermissionManagerType` (type `view_ownership`): `hasPermission(permissions,
operation, context, workspaceId)`: if operation is in the allowed-on-own list AND
`context.ownership_type === 'personal'` return `context.owned_by_id === auth/getUserId`;
else undefined (no verdict). Operation list: database.table.view.{create_filter, create_sort,
create_decoration, sort.update, sort.delete, update_field_options, update, delete, duplicate,
filter.update, filter.delete, decoration.update, decoration.delete, update_default_values,
create_group_by, group_by.update, group_by.delete, prioritize_sortings, prioritize_group_bys,
create_filter_group, filter_group.update, filter_group.delete}.
Frontend must also: group personal views separately in the views list (core does via ownership
sort), reorder only within same ownership group, receive view websocket events only for own.

### 3.2 Restricted ownership type (enterprise) `RestrictedViewOwnershipType` type `restricted`
Name key `viewOwnershipType.restricted`, description `restrictedDescription`, icon
`iconoir-shield-check`, list sort 30, compatible with every view type except `form`.
Overrides: `supportsPresenceFocus`/`enhanceRealtimePagePayload` (full table access =
`database.table.listen_to_all` on table AND `database.table.view.create_filter` on view; else
payload `page='restricted_view'`, `params={restricted_view_id: view.id, table_id: table.id}`);
`fetchingFieldsRequiresViewId` true when user lacks `database.table.list_fields` (adds `view`
query param to fields list); `getFilterContextComponent` returns
`RestrictedViewFilterContext` (extra info under filter form) only if user has
`database.table.view.update_default_values`; `getAdhocFields`, `getSortContextWarning`,
`getGroupByContextWarning`, `getDecoratorContextWarning` (warn when field-options editors have
sorts/group-bys on hidden fields / hidden fields exist; strings `viewSortContext.hiddenFieldWarning`,
`viewGroupByContext.hiddenFieldWarning`, `viewDecorator.hiddenFieldWarning` already in core
locales). Visible-field computing uses viewType.getVisibleFieldsInOrder/getAlwaysVisibleFieldIds.

### 3.3 Survey mode (`FormViewSurveyModeType`, type `survey`)
`$registry.register('formViewMode', ...)`. `getName` "Survey"; `getDescription` "One field is
visible at the same time."; icon `iconoir-reports`; `isDeactivated` false;
`getFormComponent` -> `FormViewModeSurvey` (public); `getPreviewComponent` ->
`FormViewModePreviewSurvey` (editor).
- `FormViewModeSurvey` (uses core mixin `baseFormViewMode` for props: modelValue, loading,
  submitted, title, description, coverImage, logoImage, submitText, isRedirect,
  submitActionRedirectUrl, submitActionMessage, allFields, visibleFields, showLogo; emits
  `submit`, `update:modelValue`): shows one visible field ("question") at a time, vertical
  slide animation by CSS modifiers `--before`/`--after`; fields marked hidden-via-query-param
  are rendered hidden (still validated/submitted). Buttons: "Next" (non-last) / `submitText`
  (last, with loading+disabled while submitting). Enter/submit -> validate current field (blur
  active element, mark touched, `isValid()`); if invalid stay; if last emit `submit`, else
  advance. Footer: `FormViewFooterLinks` (logo, report abuse) and up/down pagination buttons
  (disabled at ends). Tab/Shift+Tab are intercepted globally (document keydown, removed on
  unmount) to go next/previous. Field focus sets current index. After submit show
  `FormViewSubmitted` (redirect/message). Components reused from core: `FormPageField`,
  `FormViewFooterLinks`, `FormViewSubmitted`.
- `FormViewModePreviewSurvey` (editor preview; props database, table, view, fields, readOnly,
  getScrollAreaElement; emits `ordered-fields`): same one-at-a-time layout using
  `FormViewField` (with order buttons, no drag handle; hide field -> go previous + update field
  options enabled=false); last question has editable submit button text (`Editable`, saves
  `submit_text`) ; extra final "question" with `FormViewMetaControls` (success message config)
  or "no fields" notice (`formViewModePreviewForm.noFieldsTitle/Content`); footer with
  "Order fields" link (opens `ViewFieldsContext`, `allowHidingFields=false`, emits
  `ordered-fields` with order) and pagination.
- SCSS: BEM block `form-view-survey` (`__center`, `__center-inner-1/2`, `__footer`
  (`--absolute`), `__pagination`, `__pagination-buttons`, `__pagination-button`
  (`--disabled`), `__order-fields`), dedicated SCSS file imported in the module bundle; no
  `<style>` blocks; `$palette-*` variables only.

### 3.4 Row coloring
- `LeftBorderColorViewDecoratorType` type `left_border_color`, place `first_cell`, name "Left
  border", description [msg: description: colors a row's left border]; `BackgroundColorViewDecoratorType`
  type `background_color`, place `wrapper`, name "Background color", description "Color the
  background of a row". Both: `getImage` (svg illustration), `isCompatible(view)` true for
  view types grid, gallery, kanban, calendar, timeline AND not public view
  (`$store.getters['page/view/public/getIsPublic']` false); `canAdd({view})` -> `[false,
  [msg: error: only one decoration of each kind per view]]` if one of that type already in
  `view.decorations`, else `[true]`; `isDeactivated` false; `getComponent(workspaceId)` returns
  `LeftBorderColorViewDecorator` / `BackgroundColorViewDecorator`.
  Components: prop `value` (String color name, may be ""); left border renders div
  `.left-border-decorator` with class `background-color--<value>` when value; background wraps
  default slot in a div with `background-color--<value>`.
- Value providers (`$registry.register('decoratorValueProvider', ...)`):
  `SingleSelectColorValueProviderType` type `single_select_color`, name "Single select",
  description [msg: description: color rows by a single select option], icon `baserow-icon-single-select`,
  `getValue({options,fields,row})` = `row['field_'+options.field_id]?.color || ''`,
  `getDefaultConfiguration({fields})` = `{field_id: first single_select field id or null}`,
  form `SingleSelectColorValueProviderForm` (props options, database, view, table, fields,
  readOnly; uses core `ChooseSingleSelectField` with label [msg: prompt: choose the single select field that sets color]; emits `update` `{field_id}`).
  `ConditionalColorValueProviderType` type `conditional_color`, name "Conditions", description
  [msg: description: colors rows matching conditions], icon `iconoir-filter`; default conf
  `{default:null, colors:[defaultColor]}`; `getValue`: iterate `options.colors` in order; first
  color whose filters match returns its color (rows with id -1/undefined never match; empty
  filters = always match); matching uses core util `matchSearchFilters(registry, operator,
  filters, filterGroups, fields, row)` from `@baserow/modules/database/utils/view`; else "".
  Static helpers: `getDefaultFilterConf(registry,{fields,filterGroupId})` (first field with a
  compatible `viewFilter` type, default value, uuid id, `preload_values:{}`),
  `getDefaultFilterGroupConf(groupId,parentGroupId)` (AND, uuid), `getDefaultColorConf(
  excludeColors)` (`randomColor(exclude)`, operator AND, filters [], uuid).
  Both `getCompatibleDecoratorTypes()` = [left border, background].
  `ConditionalColorValueProviderForm`: title "Colors", "Add color" (appends a colour not
  already used), draggable (v-sortable handle) list of colours, each: colour swatch opening
  `ColorSelectContext`, `ViewFieldConditionsForm` (variant dark, sorted, filter groups
  supported), "Add condition", "Add condition group", "Delete color" (only when >1 colors);
  when no filters shows [msg: help text: default color] / "You can add conditions by clicking
  on the \"Add condition\" button."; every change emits `update` with the full new `{colors}`
  object; new filters dispatch `view/setFocusFilter`.
- Colour decorations in the UI: premium previously also hid/disabled for lower roles through
  `database.table.view.create_decoration` permission; keep using `$hasPermission` for those
  existing operations.

### 3.5 i18n keys (English only; one nesting level)
`viewOwnershipType.personal` "Personal", `.personalDescription` [msg: help text: only you can see this view],
`.restricted`, `.restrictedDescription` (enterprise; wording free); `viewContext.toPersonal`
"To personal"/`toCollaborative` "To collaborative" (already core); `viewDecoratorType.
leftBorderColor` "Left border", `leftBorderColorDescription` [msg: description: colors a row's left border],
`backgroundColor` "Background color", `backgroundColorDescription` "Color the background of a
row", `onlyOneDecoratorPerView` [msg: error: only one decoration of each kind per view];
`decoratorValueProviderType.singleSelectColor` "Single select", `singleSelectColorDescription`
[msg: description: color rows by a single select option], `conditionalColor` "Conditions",
`conditionalColorDescription` [msg: description: colors rows matching conditions];
`conditionalColorValueProviderForm.{addCondition "Add condition", addConditionGroup "Add
condition group", colorAlwaysApplyTitle [msg: help text: default color], colorAlwaysApply "You
can add conditions by clicking on the \"Add condition\" button.", addColor "Add color",
deleteColor "Delete color", title "Colors"}`; `singleSelectColorValueProviderForm.chooseAColor`
[msg: prompt: choose the single select field that sets color]; `formViewModeType.survey` "Survey",
`.surveyDescription` [msg: help text: one field is visible at a time]; `formViewModePreviewSurvey.
orderFields` "Order fields"; `action.next` "Next" (core). Drop all "onlyForPremium",
"deactivated", "more information", paid-feature texts.

## 4. MCP / assistant tool surface
- create_view with `ownership_type` = collaborative|personal|restricted (non-form for
  restricted); update_view ownership_type (collaborative<->personal); list views (returns only
  caller's personal views); order_views within an ownership group.
- update_form_view `mode` = form|survey.
- list/create/update/delete decorations on a view (type left_border_color|background_color;
  value_provider_type single_select_color|conditional_color; value_provider_conf as above;
  `order`).

## 5. Edge cases / validation
- Personal view for non-human actor (token/agent): create denied, existing never visible.
- Role lowered below `BASEROW_PERSONAL_VIEW_LOWEST_ROLE_ALLOWED`: own personal views vanish
  from listing, ops denied, public link of personal view 404s, personal form refuses submits.
- Other user requesting a personal view by id -> permission denied (not 404) on operations;
  listing silently excludes.
- Duplicate of a personal view keeps ownership personal/owner; order only among same
  ownership type; first id determines the group in `order_views`.
- A personal view cannot be shared publicly by someone who lacks normal public-share rights.
- Only one decoration per decorator type per view is enforced in the frontend only (`canAdd`);
  backend allows several (do not add server rule unless desired).
- A value provider incompatible with the decorator type -> 400 `ERROR_VIEW_DECORATION_VALUE_PROVIDER_NOT_COMPATIBLE`; decorating a view type with `can_decorate` false -> 400 `ERROR_VIEW_DECORATION_NOT_SUPPORTED`.
- Conditional colour import tolerates filter conversion failures (drops filter).
- Unknown ownership type string -> 400 serializer error listing valid types.

## 6. Test checklist
Backend: create personal view as viewer/commenter/editor/builder (setting variations); other
user cannot list/read/update/delete it; non-human denied; switching ownership collaborative<->
personal sets owner and permissions rechecked; ws events only to owner; trash visible only to
owner; import of personal view needs human owner; user deletion deletes their personal views;
form submit and public-view access hooks after role downgrade; `filter_queryset` for
multiple workspaces and demoted users; view_ownership manager op lists (own-view ops allowed
via CreateAndUsePersonalView, slug/public ops fall through); order/get order isolation;
restricted type: filters enforced, hidden fields/sorts/group-bys/decorations stripped, default
values rules, can_modify_rows, form incompatibility, change_ownership_type denied, comment
notification routing. Survey: create/update form with mode survey, invalid mode rejected.
Decorations: create/update/delete both types with both providers, serializer validation of
conditional conf (group references), import id remapping (field ids, select value, filters,
missing colour ids), after_field_delete and after_fields_type_change behaviours for both
providers, incompatible provider error, unsupported view type error.
Frontend (vitest): ownership types (getters, userCanTryCreate), ViewOwnershipMenuLink
visibility/click, ViewOwnershipPermissionManager (own/other/non-personal), decorator types
`isCompatible`/`canAdd`, value providers `getValue` (single select; conditional ordering,
row id -1, empty filters), default configs, survey navigation (next/previous, validation,
Tab, submit on last, hidden-via-query fields), restricted type helpers.

## 7. Dependencies / core gaps
- Everything above exists in core. Needed from the replacement app: register types in
  `ready()` (database registries listed in 2.1), register the permission manager and keep
  `"view_ownership"` in `PERMISSION_MANAGERS` unconditionally (remove the
  `if "baserow_premium" not in INSTALLED_APPS: remove` line or condition it on the new app).
- `OWNERSHIP_TYPE_PERSONAL` constant currently lives in the premium views models; core code
  (permission manager, handlers) should import it from core (suggest adding to
  `baserow.contrib.database.views.models` next to `OWNERSHIP_TYPE_COLLABORATIVE`,
  `VIEW_OWNERSHIP_TYPES`).
- Frontend premium-only imports to replace: `PremiumFeatures`, `PaidFeaturesModal`,
  `PersonalViewsPaidFeature`, `RowColoringPaidFeature`, `FormSurveyModePaidFeature`; plugin
  registration order for permission manager (`$registry.register('permissionManager', ...)`).
- Restricted views depend on enterprise role operations (`create_filter`,
  `update_field_options`, `read_default_values`, `read_view_row_comments`) and the
  `restricted_view` websocket page + `FilteredViewRowChecker`.
- Static assets: two decorator illustration SVGs (leftBorderDecorator.svg,
  backgroundDecorator.svg) must be recreated; `background-color--<name>` colour utility
  classes already exist in core SCSS.

## 8. Size and order
Backend: personal ownership type + signal cleanup (S), permission manager (M), restricted
type (M-L, overlaps RBAC), survey type (XS), decorator/value provider types + import/field-
change hooks + serializers (M). Frontend: ownership types + menu link + permission manager (S-M),
survey components + SCSS (M), decorators + 2 value-provider forms (M-L, conditional form
largest), restricted type helpers (M), i18n (S).
Order: 1 permission-manager + personal type (backend) -> 2 frontend ownership + menu ->
3 decorator/provider types (backend) -> 4 frontend decorators & forms -> 5 survey (backend
trivial, frontend) -> 6 restricted type (after enterprise roles exist) -> 7 tests.
