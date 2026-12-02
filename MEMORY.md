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
