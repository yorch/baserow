# Row comments (spec for clean-room rebuild)

Original lives in the premium package (module `row_comments`), with role/agent/assistant extras in
enterprise. In the rebuild EVERYTHING IS ALWAYS ENABLED: the original calls a premium-feature check
at the top of most handler methods (nothing to gate), and the MCP/agent/assistant tools have an
extra Advanced/Enterprise workspace check (nothing to gate; drop it, and drop the "Needs a premium
licence" suffix on MCP tool descriptions). Frontend shows a "premium only" placeholder when not
licensed and lock icons in the notification-mode menu; both are dropped.

## 1. Summary & user stories
- A workspace member opens a row's expanded modal, sees a "Comments" sidebar tab, reads the thread
  (newest at the bottom, infinite scroll upward for older), and posts rich-text comments
  (ProseMirror JSON) with @mentions of workspace collaborators.
- The author can edit their own comment (shows "(edited)") and delete it (soft delete; a
  placeholder [msg: text: comment deleted] remains in the thread). Nobody else can edit or
  delete, regardless of role.
- Mentioned users get an in-app (and email-capable) notification. Users who chose "All comments"
  for a row get a notification for every new comment on it. Posting your first comment on a row
  auto-subscribes you to "all comments" for that row (unless you already have a setting).
- Grid view shows the comment count in place of the row-expand button.
- Comments are searchable (by table, mentioned user, author, time) through MCP/AI-assistant/agent tools;
  those tools can also list a row's comments and post plain-text comments.
- Comments appear in the trash (restorable) and in action history, are cleaned up when their row is
  permanently deleted, and fire websocket events so other open clients update live.

## 2. Backend

### 2.1 Domain model (app: the premium app label `baserow_premium`; in rebuild put in a module of your choice but keep DB names for data compatibility if wanted)
**RowComment** (db_table `database_rowcomment`; mixins from core: `baserow.core.mixins.CreatedAndUpdatedOnMixin` (created_on, updated_on), `HierarchicalModelMixin` (get_parent), `TrashableModelMixin` (trashed bool, managers `objects` excl. trashed / `objects_and_trash`))
- table: FK Table (CASCADE); row_id: PositiveInteger (no FK; rows are dynamic tables)
- user: FK User, null, SET_NULL (author; null when account removed)
- comment: legacy nullable TextField, editable=False (deprecated; the original still writes the message into it at create; may be omitted in rebuild but PATCH still accepts a legacy body key `comment` as fallback for `message`)
- message: JSONField default dict (ProseMirror doc)
- mentions: M2M to User, related_name `row_comment_mentions`; always accessed through the `objects_and_identities` manager of User so identity (non-human, e.g. agent) users can be mentioned
- ordering `-created_on`; indexes: (table,row_id,-created_on), (table,-created_on) name `rowcomment_table_created_idx`, (table,user,-created_on) name `rowcomment_table_author_idx` (the latter two added concurrently with RetryableAddIndexConcurrently from `baserow.core.migration_utils`, non-atomic migration).
- get_parent() returns the row (dynamic model instance).

**RowCommentsNotificationMode** (per user+row subscription): table FK (CASCADE), row_id, user FK (null, CASCADE), mode char(32) choices `all` | `mentions` default `mentions`, created/updated mixin; unique (table,row_id,user). Missing record == `mentions`. Enum `RowCommentsNotificationModes` (MODE_ALL_COMMENTS="all", MODE_ONLY_MENTIONS="mentions"); constants ALL_ROW_COMMENT_NOTIFICATION_MODES, ROW_COMMENT_NOTIFICATION_DEFAULT_MODE.

Migrations: new tables are new (no ZDM issue). Core tables untouched.

### 2.2 Message format & mentions (core already provides, in `baserow.core.prosemirror.utils`)
`is_valid_prosemirror_document`, `extract_mentioned_user_ids`, `extract_mentioned_users_in_workspace` (queryset of collaborators incl. identities, excluding users to be deleted; raises ValueError for malformed doc), `prosemirror_doc_from_plain_text`, `prosemirror_doc_to_plain_text` (only reads FIRST block; hence a helper `row_comment_to_plain_text(message)` that joins every top-level block's text with "\n"). Schema in `baserow.core.prosemirror.schema` with a `mention` node (attr `id`).

### 2.3 REST API (all under the premium API prefix `/api/row_comments/`; tag "Database table rows"; JWT auth)
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/row_comments/{table_id}/{row_id}/` | list comments, trashed ones INCLUDED (message null, trashed true); newest first; limit/offset OR page/size pagination; max page size = setting `ROW_COMMENT_PAGE_SIZE_LIMIT`=200 |
| POST | `/api/row_comments/{table_id}/{row_id}/` | create; body `{"message": <prosemirror doc>}`; 200 returns serialized comment |
| PATCH | `/api/row_comments/{table_id}/comment/{comment_id}/` | edit; body `{"message": doc}` (same serializer as create; legacy `comment` key fallback); returns comment |
| DELETE | `/api/row_comments/{table_id}/comment/{comment_id}/` | soft delete (trash); returns comment (trashed=true, message=null) |
| PUT | `/api/row_comments/{table_id}/{row_id}/notification-mode/` | body `{"mode": "all"|"mentions"}`; 204 |
All accept optional query `view` (int view id) = permission fallback: if the user lacks the table-level comment operation, check the view-level operation on that view (only when the view's ownership type allows it; core helper `baserow.contrib.database.views.utils.check_permissions_with_view_fallback(table_op, view_op, user, table, view, row_ids)`); with a view the row-existence check is also view-scoped (`RowHandler.has_row/get_row(..., view=view)`).
Serializer RowComment: `id, user_id, user_type (user.profile.user_type, nullable), first_name (user.first_name), table_id, row_id, message (null if trashed), created_on, updated_on, edited (updated_on > created_on), trashed`.
Create validates message with the prosemirror validator -> body validation error `ERROR_REQUEST_BODY_VALIDATION` ([msg: error: message must be a valid ProseMirror document]).
Error codes: `ERROR_ROW_COMMENT_DOES_NOT_EXIST` 404 [msg: error: row comment not found]; `ERROR_USER_NOT_COMMENT_AUTHOR` 400 [msg: error: requester is not the comment's author]; `ERROR_INVALID_COMMENT_MENTION` 400 [msg: error: cannot mention non-members]; reused core: `ERROR_TABLE_DOES_NOT_EXIST` 404, `ERROR_ROW_DOES_NOT_EXIST` 404, `ERROR_VIEW_DOES_NOT_EXIST` 404, `ERROR_USER_NOT_IN_GROUP` 400, permission denied -> `ERROR_NO_PERMISSION_TO_TABLE` 401. Write endpoints are `transaction.atomic` and go through action types (below).
Row-list responses: two RowMetadataTypes (registry `baserow.contrib.database.rows.registries.row_metadata_registry`, base `RowMetadataType`) are exposed when listing rows with `include=metadata`:
- `row_comment_count`: {row_id: count of non-trashed comments} (only rows with >=1)
- `row_comments_notification_mode`: {row_id: mode} for the requesting (real, authenticated Django) user, only rows whose mode differs from the default `mentions`; empty for non-users.

### 2.4 Handler behaviour (RowCommentHandler; static/class methods)
- get_comments(user, table_id, row_id, include_trash, view_id): need READ comments permission (table, or view fallback); row must exist (and be visible in view if given); returns queryset (select user profile) newest first.
- get_comment_by_id(user, table_id, comment_id, view_id): comment must exist (non-trashed manager) else RowCommentDoesNotExist; read permission checked on its row; row must still exist else RowCommentDoesNotExist.
- create_comment: table-level create-comment permission (or view fallback), row must exist, validate doc (InvalidRowCommentException), resolve mentions in workspace (invalid -> InvalidRowCommentMentionException; note: mentioned ids not in the workspace are silently dropped by the filter; only malformed docs raise), save, set mentions, send `row_comment_created(row_comment, row, user, mentions=list)`.
- update_comment: update-comment permission (or view fallback); ONLY the author may update (UserNotRowCommentAuthorException) - this check happens even for admins; validate doc; replace message and mentions; touches updated_on; sends `row_comment_updated(... mentions=<only newly added mentions>)` so only newly mentioned users are notified.
- delete_comment: delete-comment permission (or fallback); ONLY the author; trashes via core `TrashHandler.trash(user, workspace, database, comment)`; sends `row_comment_deleted(row_comment, user, mentions)`.
- collect_comment_recipients(comment, exclude_ids): subscribers (mode all) for that row, excluding the author and mentioned users, then filtered to those allowed read-comments on the table (core `CoreHandler.check_permission_for_multiple_actors`); those who fail table-level are additionally offered to every view ownership type via the NEW-ish hook `ViewOwnershipType.get_users_to_notify_for_row_comment(table,row_id,users)` (core base returns []; enterprise "restricted" ownership overrides: users who have view-level read-comments permission on any restricted view in which the row is visible, computed with `FilteredViewRowChecker`). 
- update_row_comments_notification_mode(user, table_id, row_id, mode, include_user_in_signal=False, view_id, skip_permission_check=False): validates mode (InvalidRowsCommentNotificationModeException, a ValueError); permission = read comments (+ row exists) unless skipped; update_or_create the record (even for "mentions" the row is stored); sends `row_comments_notification_mode_updated`.
- search_comments(user, workspace, tables, mentioned_user_ids, author_ids, created_after, created_before, limit=20, offset=0) -> (comments, has_more): requires, for every table, both read-comments operation AND read-row operation (`database.table.list_comments` and `ReadDatabaseRowOperationType`) else permission error; newest first by (created_on, id) desc; filters AND-combined (created_after inclusive, created_before exclusive); mention filter via the mentions through table; has_more = more candidates matched than the page, computed BEFORE dropping comments whose row is trashed (pages may be short/empty); comments on trashed rows are dropped; results include author and mentions (identities too). Must be efficient for many tables (per-table limited newest queries unioned when no mention filter).

### 2.5 Permissions / operations
Operation types (base `baserow.contrib.database.table.operations.DatabaseTableOperationType`, registered in `operation_type_registry`), type ids: `database.table.list_comments` (Read), `database.table.create_comment`, `database.table.update_comment`, `database.table.delete_comment`, `database.table.restore_comment`. Context = the table.
Core (MIT, already exists) view-level twins in `baserow.contrib.database.views.operations` (`ViewRowOperationType`): `database.table.view.list_comments|create_comment|update_comment|delete_comment|restore_comment`.
- Without enterprise roles, the default permission manager lets any workspace member do everything.
- Enterprise roles (`baserow_enterprise.role.default_roles`): role `COMMENTER` = VIEWER operations + all five table comment ops + all five view comment ops + `ReadDatabaseRowHistoryOperationType`. `EDITOR` extends COMMENTER, so Editor/Builder/Admin can comment; Viewer / No access / read-only cannot (no list either: the sidebar is hidden when neither table nor view list_comments is allowed). Role names in enterprise are already in core-repo-adjacent enterprise; the rebuild must add the comment operations to those role operation lists.
- Authorship rule is separate from permissions: edit and delete additionally require author==requester at handler level (error ERROR_USER_NOT_COMMENT_AUTHOR). Frontend only offers the "..." menu on the user's own comments.
- Agent tools: `AgentToolNeeds.COMMENT` (backend/src/baserow/contrib/agent/registries.py, exists in core) - reading comments needs the same as writing; the agent identity needs comment permission.
- Restore operation `restore_comment` is checked by trash restoration (below).

### 2.6 Action types (registry `baserow.core.action.registries.action_type_registry`; scope = `TableActionScopeType.value(table_id)`; description context `TABLE_ACTION_CONTEXT`)
- `create_row_comment` "Create row comment": params comment_id, message, row_id, table_id/name, database_id/name, workspace_id/name. `do(user, table_id, row_id, message, view_id=None)`.
- `update_row_comment` "Update row comment": same params + original_message; `do(user, table_id, row_comment_id, comment_content(doc), view_id)`.
- `delete_row_comment` "Delete row comment": `do(user, table_id, row_comment_id, view_id)`.
They are recorded in action history/audit but are NOT undoable/redoable (they do not implement the undo/redo mixin); undo for deletion is via trash.
Descriptions: [msg: audit text: a comment was added to a row (ids as placeholders)] / "...has been updated in row..." / "...has been deleted from row...".

### 2.7 Trash
Trashable item type `row_comment` (`baserow.core.trash.registries.TrashableItemType`, registry `trash_item_type_registry`): model RowComment; parent not required; trash only sets trashed=True (updated_on untouched, so "edited" isn't triggered); restore sets trashed=False and sends `row_comment_restored(row_comment, user=trashed_by)`; permanent delete removes row; get_parent = the (possibly trashed) row, raising TrashItemDoesNotExist if table/row gone; owner = comment author; display name is a single space; restore permission = `database.table.restore_comment` in the table context. Receiver on core trash signal `permanently_deleted` (sender "row"): deletes all comments of that table+row when a row is permanently deleted.

### 2.8 Signals (Django signals, module signals): `row_comment_created(row_comment,row,user,mentions)`, `row_comment_updated(...,mentions=new only)`, `row_comment_deleted(row_comment,user,mentions)`, `row_comment_restored(row_comment,user)`, `row_comments_notification_mode_updated(user,table,row_id,mode,include_user_in_signal)`.

### 2.9 Notifications (core: `baserow.core.notifications.registries.NotificationType`, `EmailNotificationTypeMixin`, `notification_type_registry`, `NotificationHandler.create_direct_notification_for_users`)
Both types have `has_web_frontend_route = True`, workspace-scoped, sender = comment author. Data payload (same for both): database_id, database_name, table_id, table_name, row_id, row_name (str of the row primary value), comment_id, message (prosemirror doc).
- `row_comment_mention`: on create -> notify all mentioned users; on update -> notify only newly added mentions. Email title: "%(user)s tagged you in a comment on row %(row_name)s of %(table_name)s." (user=sender first_name; row_name fallback row_id). Email description = plain text of message.
- `row_comment`: on create -> notify subscribers (mode all; section 2.4) who are not author and not mentioned. Email title: "%(user)s posted a comment in row %(row_name)s in %(table_name)s."
- On create, if the author is a human (core `baserow.core.user.identity.is_human`) and has no notification-mode record for that row, set it to `all` (skip permission check, `include_user_in_signal=True` so their own session also gets the ws event).
Receivers are connected via Django `@receiver` on the signals; wire in AppConfig.ready.

### 2.10 Websocket events (page type "table": `baserow.ws.registries.page_registry.get("table").broadcast(payload, ignore_web_socket_id, table_id=...)` inside `transaction.on_commit`; sender's websocket id excluded)
- `row_comment_created|updated|deleted|restored`: `{"type": ..., "row_comment": <RowComment serializer data>}` (deleted/restored carry trashed flag, message null if trashed).
- `row_comments_notification_mode_updated`: `{"type","table_id","row_id","mode"}` sent to the single user via `baserow.ws.tasks.broadcast_to_users.delay([user.id], payload, ignore_web_socket_id)`; the sender session is ignored unless include_user_in_signal.
Note: table page broadcast reaches everyone on the table page, including users who couldn't read comments; the original does not filter.

### 2.11 Settings / env
`ROW_COMMENT_PAGE_SIZE_LIMIT = 200` (Django setting set by the premium settings hook; no env var).

### 2.12 Import/export
None: comments are not exported/duplicated with tables. Deleting a table cascades.

## 3. Frontend (Nuxt/Vue 3, Vuex)
Registrations (core registries): 
- `$registry` namespace `rowModalSidebar` (class `RowModalSidebarType` in web-frontend/modules/database/rowModalSidebarTypes.js): type `comments`, name i18n `rowCommentSidebar.name` ("Comments"), order 0, component RowCommentsSidebar, deactivated unless user has table `database.table.list_comments` or (view given and) view `database.table.view.list_comments`; selected by default; `getActionComponent(row)` returns the notification-mode bell component only when `row._.metadata` exists.
- Notification registry `notification`: types `row_comment_mention` and `row_comment` (class NotificationType, `baserow/modules/core/notificationTypes.js`): icon component `NotificationSenderInitialsIcon`, content components below, `getRoute(data)` -> `tableRouteResetViewIfNeeded(router,{databaseId:data.database_id, tableId:data.table_id, rowId:data.row_id})` (opens the row).
- Application type override: `getRowExpandButtonComponent()` of DatabaseApplicationType returns GridViewRowExpandButtonWithCommentCount (in the grid, if the row has `_.metadata.row_comment_count` and user may list comments, show the count (as number if <100, else a multi-bubble icon, title "N comments"), clicking opens the row modal; else the plain expand button).
- Vuex module `row_comments` (namespaced); service module with endpoints in section 2.3 (default page size 50, offset based; view query param appended when set).
- Realtime events registered: the 5 types above -> store actions forceCreate / forceUpdate (deleted & restored too) / forceUpdateNotificationMode.
- Error handlers for `ERROR_USER_NOT_COMMENT_AUTHOR` ([msg: role description: cannot update or delete] / [msg: rule: only the author may edit or remove a comment]) and `ERROR_INVALID_COMMENT_MENTION` ("Invalid mention" / [msg: error: mentioned user does not exist]).
- Paid-feature registry entries (marketing blurbs) are dropped in rebuild.

Store state: comments[], loading, loaded, currentCount, totalCount, loadedRowId, loadedTableId, nextTemporaryCommentId(-1 counting down). Behaviours:
- fetchRowComments resets list and loads first 50; fetchNextSetOfComments loads with offset=currentCount; ADD dedups by id; sorted getter orders by created_on desc then the sidebar renders list reversed so newest at the bottom (InfiniteScroll `reverse`, loads older on scroll).
- postComment: optimistic temporary comment (negative id, isTemporary) -> replaced with server comment; removed on error and error rethrown. forceCreate only adds to the list when the row/table is the one loaded, increments totalCount, and always increments `row_comment_count` row metadata in all views (calls `viewType.rowMetadataUpdated(...)` of every registered view type, prefix 'page/').
- updateComment optimistic (message, updated_on now, edited true) with rollback on failure; deleteComment optimistic mark trashed, then decrement count (count 1 -> null) and apply server result, rollback on failure; forceUpdate adjusts counts when trashed flag flips (deleted -> -1, restored -> +1).
- updateNotificationMode optimistic: updates row metadata `row_comments_notification_mode` in all views plus `rowModal/updateRowMetadata` (root), reverts on error; forceUpdateNotificationMode for realtime.

Components (all under `components/row_comments/`, BEM scss `assets/scss/components/row_comments.scss` + `row_edit_modal_comments_notification_mode.scss`, imported in components/all.scss; no `<style>` blocks; Composition API preferred for new code):
- RowCommentsSidebar (props database, table, row, view?): loads comments on mount and when `row.id` changes (only if row id is an integer, i.e. persisted). Empty state icon `iconoir-multi-bubble` with text [msg: empty state: no comments yet, write the first one below] or, when user cannot create, [msg: empty state: no comments on the row]; list grouped with day separators (core helpers `shouldDisplayDateSeparator`, `formatDateSeparator` from database utils/date); footer RichTextEditor (core `components/editor/RichTextEditor.vue`, props mentionable-users = workspace collaborators, placeholder "Comment", Enter submits (`enter-stop-edit`), shift-enter newline) shown only if user may create (table `database.table.create_comment` or view variant). Edit/delete rights: table or view `update_comment` / `delete_comment` permissions passed to each comment.
- RowComment: right-aligned styling for own comments, others show avatar/initials + name; own shows "You"; deleted authors "Anonymous"; identity (agent) authors show the subject avatar component (registry `subject`, `auth.User`) with aria-label i18n `subjectType.identity`; time (localized LT) with tooltip "created: <L LT>" plus "edited: ..." when edited, and while pending "creating/updating/deleting"; "(edited)" suffix; trashed shows [msg: text: comment deleted]; own, non-trashed comments show a "..." trigger opening RowCommentContext; edit mode shows editor editable with Cancel/Save buttons (action.cancel/action.save), saving only when content dirty, clicking outside cancels, Enter saves; delete disabled while creating.
- RowCommentContext: menu "Edit comment" / "Delete comment" (disabled per permission).
- RowEditModalCommentNotificationMode: bell icon (iconoir-bell) next to the sidebar; context with two options: "Only mentions" - [msg: option label: notify only when tagged] and "All comments" - [msg: option label: notify on every comment on the row]; active check; undefined metadata counts as mentions.
- RowCommentMentionNotification / RowCommentNotification: notification content (mixin core `mixins/notificationContent`): title i18n `rowCommentMentionNotification.title` [msg: notification text: sender tagged you in a comment (placeholders)], `rowCommentNotification.title` [msg: notification text: sender commented on a row (placeholders)], `deletedUser` "A deleted user" (struck-through) when sender missing; below it a read-only RichTextEditor rendering `data.message` with collaborators; whole thing is a nuxt-link to the row route, marks as read, emits close-panel.
- GridViewRowExpandButtonWithCommentCount as above.

i18n (en) groups: rowCommentSidebar {name "Comments", noComment, readOnlyNoComment, comment "Comment"}, rowComment {you "You", anonymous "Anonymous", creating "creating", updating "updating", deleting "deleting", created "created", edited "edited", commentTrashed, errorUserNotCommentAuthorTitle/errorUserNotCommentAuthor, errorInvalidCommentMentionTitle/errorInvalidCommentMention}, rowCommentContext {edit, delete}, rowCommentMentionNotification, rowCommentNotification, RowEditModalCommentNotificationMode {modeMentionsTitle "Only mentions", modeMentionsDesc, modeAllTitle "All comments", modeAllDesc}. Strings quoted above. Drop `onlyPremium` and `more`.

## 4. MCP / assistant / agent tool surface
Shared functions (module of tool functions using `baserow.core.tools` `ToolContext`, `tool_execution`, `ToolInputError`, `item_error_message`; pydantic params):
- `list_row_comments(table_id, row_id, page=1, size=20 (1..100))` -> `{comments:[{id,user_id,user_name,text(plain),mentions:[{id,name}],created_on(iso),edited}], count}`; non-trashed, newest first; table must be in context workspace and visible to user.
- `search_row_comments(database_id, table_ids?, mentioned_users?, authors?, created_after?, created_before?, page (1..100), size(1..100))` -> `{comments:[{...above fields + table_id, table, row_id, row (primary value, omitted if user can't list rows)}], has_more}`. mentioned_users/authors: list (max 20) of user id, `0` = acting user, or a name fragment (case-insensitive contains on first_name over workspace collaborators incl. identities; no match -> ToolInputError [msg: error: nobody in the workspace has that name]); table_ids max 50, each must be a visible table of the database (else Table.DoesNotExist); omitted/empty = all tables where user has both comment-read and row-list permission (helper `baserow.contrib.database.tools.tables.permitted_tables`, `get_database`); more than 50 searched tables -> ToolInputError with hint [msg: parameter help: pass table_ids to limit the search to some tables]; naive datetimes interpreted in ctx timezone (default UTC).
- `create_row_comments(table_id, comments:[{row_id, text (1..10000 chars, stripped)}] max 100)` -> `{created_comments:[{id,row_id,text}], errors:[{index,row_id,error}]}`; text converted to a doc with one paragraph per non-blank line; NO mentions; each comment in its own transaction through CreateRowCommentActionType (so notifications fire); per-item failures are reported, but permission/feature errors abort the whole call; empty list -> validation error [msg: error: at least one comment is required]
Registrations: 
- MCP registry `baserow.core.mcp.registries` `FunctionMCPTool` subclasses: `list_row_comments` (group GROUP_DATABASE_READ, title "List row comments", read_only), `search_row_comments` (READ, "Search row comments", read_only), `create_row_comments` (GROUP_DATABASE_EDIT, "Create row comments", not read-only, not destructive); registered with `mcp_tool_registry`.
- Enterprise agent tools (`baserow.contrib.agent.registries.agent_tool_type_registry`, base `DatabaseAgentToolType`, `needs=AgentToolNeeds.COMMENT`): `list_row_comments` (requires list_table_rows; step facts count), `search_row_comments` (requires list_databases), `create_row_comments` (requires list_table_rows, changes_data=True, step_count_argument "comments"); each defines get_step_preview (table/database/row names; for create a list of {row, text}) and get_step_facts ({count}).
- Enterprise AI assistant: tool type `row_comments` in the assistant tool registry, with three pydantic-ai tool functions wrapping the shared ones (extra `thought` param; status messages "Reading the comments...", "Searching the comments...", "Posting the comments..."); docstrings guide the model ([msg: filter label: comments mentioning me] is mentioned_users=[0]; creating says mentions aren't supported). Also routed in assistant tool routing as database tools.
- Related but out of scope here: enterprise "row comment posted" trigger (service type `local_baserow_row_comment_posted`, automation node trigger, agent trigger). Fires after create; spec separately.

## 5. Edge cases / validation / limits
- Invalid doc -> 400 body validation; mention of user outside workspace is dropped silently when parsing, malformed mention node -> ERROR_INVALID_COMMENT_MENTION.
- Deleted-user authors: user_id null, first_name missing -> UI "Anonymous".
- Updating/deleting a comment on a trashed row or trashed comment -> RowCommentDoesNotExist (404) because the lookup uses non-trashed manager and checks row.
- Editing a comment does not re-notify existing mentions; removing a mention doesn't notify.
- Trash/restore never changes updated_on (no spurious "edited").
- Row permanently deleted => comments gone; row trashed => comments hidden from search, not deleted; restore row restores visibility.
- Limits: page size 200 (API); tools: size<=100, page<=100, <=100 comments per create call, 20 user refs, 50 tables.
- Auto-subscribe the first-time commenter only if no record exists; AI/identity users are not auto-subscribed.
- Notification-mode endpoint requires comment READ permission, not create.

## 6. Test checklist
Handler: create/get/update/delete permission matrix (table + view fallback incl. restricted views); author-only edit/delete; invalid doc; mentions extraction/invalid; new-mention-only notifications on update; notification recipients (subscribers minus author minus mentioned; permission filtering incl. view ownership hook); auto-subscribe on first comment; mode update + validation; search (filters, ordering, pagination, has_more, trashed row exclusion, permission denial, many tables); API: all endpoints, error codes, pagination styles, trashed comment shape, `view` param; metadata types (count, notification mode); ws events payload and ignore-sender (all 5); trash type (trash, restore signal, permanent delete, parent trashed/deleted, restore permission); row permanent delete cleanup; action types registered and recorded, not undoable; notification type titles & email text; MCP tools list/search/create (plain text->doc, per-item errors, user ref resolution, table limits); roles: Commenter/Editor have ops, Viewer doesn't; frontend: store (optimistic create/rollback, counts in views, dedup, realtime), RowComment component (own vs other, edit/save/cancel, trashed), sidebar (permissions, empty states), notification components & routes, grid expand button count, sidebar type deactivation.

## 7. Dependencies / core hooks required
Exist in core already (name them): `ViewOwnershipType.get_users_to_notify_for_row_comment` (views/registries.py), view-level comment operation types (views/operations.py, registered in database app), `check_permissions_with_view_fallback`, row metadata registry, `rowModalSidebar` registry and `RowModalSidebarType`, `getRowExpandButtonComponent` on application type, `AgentToolNeeds.COMMENT`, `baserow.core.tools`, `baserow.core.prosemirror`, core `RichTextEditor`, notification registries, trash registries, action registries, ws page registry. Must be provided by the rebuild: the operations + comment role entries in enterprise role definitions; wiring of premium-style comment module into app registry (operations, action types, trash type, notification types, row metadata types, MCP tools, signal receivers, ws receivers, URL include `row_comments/` under the premium/main API, setting ROW_COMMENT_PAGE_SIZE_LIMIT); frontend plugin registrations and realtime handlers. Core must NOT import the comment module (the core already references only operation ids/hook names). The agent trigger "row comment posted" depends on `row_comment_created`.

## 8. Size & order
Backend ~14 items: models+migrations, operations, handler, actions, signals/receivers, notification types, metadata types, trash type, serializers+errors+views+urls, ws receivers, tools+MCP, enterprise roles + ownership hook, agent/assistant tool wrappers, tests. Frontend ~9: service, store, realtime, sidebar type, 5 components + scss, notification types, grid button, i18n, tests.
Order: models -> operations -> handler -> actions/signals -> API -> trash -> notifications/metadata/ws -> tools/MCP -> roles -> frontend store/service -> components -> notification renderers/grid button -> agent/assistant wrappers.
