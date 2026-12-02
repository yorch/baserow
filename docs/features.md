# Features

This fork of Baserow is released under the [MIT License](../LICENSE) and is fully open
source. There are no editions, subscriptions, licence keys or seat limits: every
feature below is part of the regular code base and **always on**. Features that are
paid add-ons in upstream Baserow were rebuilt from scratch as original MIT code (see
[fresh installs only](installation/fresh-installs-only.md) for what that means when you
move from an upstream installation). The upstream project and its authors are credited
in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md) and the `LICENSE` file.

The code of each feature group lives in its own Django app and Nuxt module, which keeps
them easy to find.

| Feature group                                                                    | Backend (`backend/src/baserow/contrib/`) | Frontend (`web-frontend/modules/`) |
| -------------------------------------------------------------------------------- | ---------------------------------------- | ---------------------------------- |
| Kanban, calendar (with iCal feed) and timeline views                             | `extra_views`                            | `extra_views`                      |
| Personal views, form survey mode, row coloring                                   | `view_features`                          | `view_features`                    |
| JSON, XML and Excel export                                                       | `export_types`                           | `export_types`                     |
| Row comments and mentions                                                        | `row_comments`                           | `row_comments`                     |
| AI field                                                                         | `ai_field`                               | `ai_field`                         |
| Dashboard charts (bar, line, pie), hide logo                                     | `dashboard_charts`                       | `dashboard_charts`                 |
| Data sync types (Jira, GitHub, GitLab, HubSpot, local table, two-way PostgreSQL) | `data_sync_types`                        | `data_sync_types`                  |
| Semantic search                                                                  | `semantic_search`                        | `semantic_search`                  |
| Roles and teams                                                                  | `rbac`                                   | `rbac`                             |
| SSO (SAML, OpenID Connect, OAuth2) and application user sources                  | `sso`                                    | `sso`                              |
| Audit log, field level permissions, secure file serve                            | `access_security`                        | `access_security`                  |
| Automatic snapshots, data scanner                                                | `workspace_automation`                   | `workspace_automation`             |
| Date dependencies                                                                | `date_dependency`                        | `date_dependency`                  |
| Code runner, builder extras (custom code, extra elements)                        | `builder_extras`                         | `builder_extras`                   |
| Agents: public chat, website widget, participation rules                         | `agents`                                 | `agents`                           |
| AI assistant (Kuma)                                                              | `assistant`                              | `assistant`                        |

## Views and the grid

- **Views**: grid, gallery and form, plus **kanban**, **calendar** (with an iCal feed)
  and **timeline**.
- **Personal views**: views only their creator can see and use.
- **Form survey mode**: show one question at a time.
- **Row coloring**: color rows by a single select field or by conditions.

## Data

- **Export types**: besides CSV, export tables and views as **JSON**, **XML** or
  **Excel**.
- **Row comments**: threaded discussion on rows, with `@` mentions and notifications.
- **AI field**: generate cell values with a language model, with optional automatic
  updates. See [AI providers](installation/ai-providers.md).
- **Date dependencies**: link date ranges so that moving one row reschedules the ones
  that depend on it.
- **Data sync types**: keep a table in sync with Jira, GitHub, GitLab, HubSpot, another
  Baserow table or a PostgreSQL table (two-way). Syncs can run periodically.
- **Semantic search**: search the meaning of your data, powered by embeddings. See
  [semantic search](technical/semantic-search.md).
- **Snapshots**: manual and automatic (scheduled) snapshots of applications.
- **Data scanner**: instance admins can scan the data for patterns such as personal
  data.

## Dashboards and applications

- **Dashboard charts**: bar, line and pie chart widgets on top of grouped aggregations.
  The Baserow logo can be hidden on dashboards.
- **Builder extras**: custom CSS, JavaScript and HTML in applications, extra elements,
  and the sandboxed **code runner** to run JavaScript in application workflow actions
  and automation nodes (see the `BASEROW_ENTERPRISE_CODE_RUNNER_*` variables in the
  [configuration](installation/configuration.md)).
- **Application user sources**: let visitors of an application sign in with a local
  Baserow table or through SAML and OpenID Connect.

## Access and security

- **Roles and teams**: workspace, database and table roles (Admin, Builder, Editor,
  Commenter, Viewer, and so on) that can be assigned to users and teams.
- **Single sign-on**: SAML, OpenID Connect and OAuth2 providers (Google, GitHub,
  Facebook, GitLab and generic) managed by instance admins.
- **Audit log**: who did what, for workspace admins and for instance admins, with
  export and retention settings.
- **Field level permissions**: restrict who can edit a field.
- **Secure file serve**: serve user files through the backend, only to users with
  access. See [secure file serve](installation/secure-file-serve.md).

## AI

- **Kuma, the AI assistant**: a chat that builds and edits databases, applications,
  automations and dashboards. It uses the same tools as the MCP server, so both stay in
  step. See [AI assistant](installation/ai-assistant.md).
- **Agents**: AI agents with channels, including a **public chat** and an embeddable
  **website widget**, and participation rules that decide who may chat with, approve
  or continue an agent run.
- **MCP server**: connect Claude, ChatGPT and other MCP clients to your workspace, or
  to the whole instance with a staff-scoped admin endpoint. See [MCP](mcp/index.md).

## Privacy

- **No telemetry**: this fork does not phone home. PostHog, Sentry, chat widgets and
  calls to baserow.io were removed. [OpenTelemetry](installation/monitoring.md) is
  supported, and is off unless you configure an exporter yourself.
- There is no licence server, no seat counting and no upsell UI.

## Images

CI publishes the images to the GitHub Container Registry as
`ghcr.io/yorch/baserow/<image>`: `baserow` (all-in-one), `backend`, `web-frontend` and
`cloudron`. See [the CI documentation](../.github/workflows/README.md).
