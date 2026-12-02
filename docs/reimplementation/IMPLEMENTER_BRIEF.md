# Implementer brief (clean-room stage 2)

You are rebuilding ONE feature group of Baserow that used to be paid (premium/enterprise) as
**original MIT-licensed code** inside the core packages.

## Clean-room rules (non-negotiable)
- Work ONLY from `docs/reimplementation/specs/<your spec>.md`, the MIT core code in this repo,
  and public knowledge. Never recover, read or copy the deleted `premium/` and `enterprise/`
  code: no `git show`, `git log -p`, `git checkout <old-sha> -- premium`, no reading
  `.claude/worktrees/*` of old agents, no scratchpad copies of old code. If the spec is unclear,
  decide sensibly yourself and note the decision in your report; do not go looking at old code.
- Write your own structure, names and tests. The spec is behaviour/interface only.
- **No licensing, seats, subscriptions, paid-feature modals or upsell UI.** Everything is always on.
- No telemetry, no calls to baserow.io.

## Layout
- Backend: new Django app `backend/src/baserow/contrib/<app>/` (name given in your task) with
  `apps.py` (AppConfig, `ready()` registers into core registries), `models.py`, `migrations/`
  (fresh `0001_initial`, zero-downtime safe: new tables only, `db_default`/null for any new column
  on existing core tables), `api/` (views, serializers, urls, errors), `handler.py`, `actions.py`,
  `tasks.py`, etc. following `.agents/skills/manage-backend-layers` and `baserow-registry`.
  Register the app by appending its dotted path to the default of `BASEROW_BUILT_IN_PLUGINS`
  (or the built-in INSTALLED_APPS mechanism used in `backend/src/baserow/config/settings/base.py`;
  keep this to a one-line change) and mount API urls the way core apps do.
- Backend tests: `backend/tests/baserow/contrib/<app>/` (pytest; use the shared fixtures in
  `backend/src/baserow/test_utils/fixtures`). Cover the spec's test checklist.
- Frontend: new Nuxt module `web-frontend/modules/<app>/` (`module.js`, `plugin.js`,
  `components/`, `store/`, `assets/scss/` + BEM, `locales/en.json` (English ONLY, one nesting
  level), `services/`, registries) registered by adding one line to `baserowModules` in
  `web-frontend/config/nuxt.config.base.ts` (after `core`). Vue 3 composition API for new
  components, no `<style>` blocks (dedicated SCSS imported through the module's SCSS bundle),
  `$palette-*` colours.
- Frontend tests: `web-frontend/test/unit/<app>/` (vitest; see `.agents/skills/write-frontend-unit-test`).
- MCP: if the spec lists MCP/assistant tools, register them via the core MCP tool registry
  (`baserow.core.mcp`), using the shared `@tool_execution` pattern already used by other contribs.
- If the spec says core is missing a hook, add it to core minimally and mention it in the report.
- Do not edit other feature groups' directories. Edits to shared files (settings plugin list,
  nuxt module list, en.json of core) must be minimal one-liners to ease merging.

## Verification (honest reporting required)
- Use your OWN database to avoid colliding with other agents running tests concurrently:
  `export DATABASE_NAME=baserow_<app> REDIS_HOST=localhost DATABASE_HOST=localhost` (start the
  local Postgres/Redis if they are down; check how earlier sessions did it: `pg_isready`).
- `cd backend && uv sync`, `uv run python manage.py check`,
  `uv run python manage.py makemigrations --check --dry-run` must be clean for your app,
  `uv run ruff check src tests && uv run ruff format --check src tests` clean,
  run your tests serially (`uv run pytest tests/baserow/contrib/<app>`) and also a smoke subset
  of core tests that touch registries you extended.
- Frontend: `cd web-frontend && yarn install --ignore-scripts`, prettier on your files, vitest on
  your specs, plus a quick `npx nuxt prepare`.
- Commit in your worktree (several logical commits are fine) with trailers
  `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>` and
  `Claude-Session: https://claude.ai/code/session_01Kj7fTBfcLmukxPPwgahVsg`.
- Final report (concise): what was built vs spec sections skipped/deferred, decisions where the
  spec was ambiguous, core hooks added, test counts and failures, known gaps.
