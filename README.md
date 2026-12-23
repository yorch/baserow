## OpenBaserow (unofficial MIT fork of Baserow): the fully open-source no-code platform for your data, AI agents, and apps

OpenBaserow is an open-source no-code platform where your team and AI agents work on the
same data. Organize your data in a shared database, then build AI agents,
automations, applications, and dashboards on top of it, all without writing code.
Self-host it on your own infrastructure to keep full control of your data.

This repository is an independent, unofficial fork of
[Baserow](https://github.com/baserow/baserow) that is **100% MIT licensed**. Every
feature that is a paid premium or enterprise add-on upstream was rebuilt as original
MIT code and is **included and always on**: there are no editions, licence keys, seat
limits or upsell screens, and **no telemetry**.

OpenBaserow is the name this fork uses for the project. It is not affiliated with or
endorsed by Baserow B.V.; Baserow is a trademark of Baserow B.V.

OpenBaserow has five builders that work together:

- **Databases**: a spreadsheet-like database that combines ease of use with powerful
  data organization.
- **AI agents**: give agents tasks to carry out on your data, alongside your team.
- **Automations**: replace repetitive manual work with automated workflows.
- **Applications**: build apps and portals, and publish them on your own domain.
- **Dashboards**: visualize your data with charts and summaries.

## What is included

Everything below is part of the regular code base. See [docs/features.md](docs/features.md)
for details and where each feature lives.

- **Views**: grid, gallery, form, **kanban**, **calendar** (iCal feed) and
  **timeline**, **personal views**, **form survey mode** and **row coloring**.
- **Data**: **JSON, XML and Excel export**, **row comments** with mentions, the
  **AI field**, **date dependencies**, **data sync types** (Jira, GitHub, GitLab,
  HubSpot, local table and two-way PostgreSQL), **semantic search**, manual and
  **automatic snapshots**, and the **data scanner**.
- **Dashboards and applications**: **charts**, custom code, the sandboxed **code
  runner** and other builder extras.
- **Access and security**: **roles and teams**, **SSO** (SAML, OpenID Connect and
  OAuth2), the **audit log**, **field level permissions** and **secure file serve**.
- **AI**: **Kuma**, the built-in AI assistant, **agents** (public chat, website widget
  and participation rules).
- **MCP server**: connect Claude, ChatGPT and other MCP clients over OAuth. Everything
  Kuma can do, and most other actions, are available as MCP tools, grouped so users
  choose what a client may do. Instance admins can also create a staff-scoped admin
  endpoint to administer the whole instance. See [docs/mcp](docs/mcp/index.md).
- **Headless and API first**, built on [Django](https://www.djangoproject.com/),
  [Vue.js](https://vuejs.org/) and [PostgreSQL](https://www.postgresql.org/).

## Quick start

Images are built and published to the GitHub Container Registry by this repository's
CI (see [CI/CD](docs/development/ci-cd.md)):

| Image                                | Purpose                                 |
| ------------------------------------ | --------------------------------------- |
| `ghcr.io/yorch/baserow/baserow`      | All-in-one image, the easiest way to go |
| `ghcr.io/yorch/baserow/backend`      | Standalone backend service              |
| `ghcr.io/yorch/baserow/web-frontend` | Standalone web-frontend service         |
| `ghcr.io/yorch/baserow/cloudron`     | Cloudron package                        |

```bash
docker run -v baserow_data:/baserow/data -p 80:80 -p 443:443 ghcr.io/yorch/baserow/baserow:3.0.0
```

> **Fresh installs only.** This fork cannot upgrade a database created by an upstream
> Baserow installation that used the premium or enterprise plugins, because the
> rebuilt features use their own tables. See
> [docs/installation/fresh-installs-only.md](docs/installation/fresh-installs-only.md)
> for how to move your data.

![OpenBaserow database builder](docs/assets/screenshot.png "OpenBaserow database builder screenshot")

![OpenBaserow Kuma AI assistant](docs/assets/screenshot_kuma.png "OpenBaserow Kuma AI assistant screenshot")

![OpenBaserow agent builder](docs/assets/screenshot_agent_builder.png "OpenBaserow agent builder screenshot")

![OpenBaserow automation builder](docs/assets/screenshot_automation_builder.png "OpenBaserow automation builder screenshot")

![OpenBaserow application builder](docs/assets/screenshot_application_builder.png "OpenBaserow application builder screenshot")

![OpenBaserow dashboard builder](docs/assets/screenshot_dashboard_builder.png "OpenBaserow dashboard builder screenshot")

## Get Involved

See [CONTRIBUTING.md](./CONTRIBUTING.md) for how to get involved. Issues and pull
requests for this fork go to https://github.com/yorch/baserow.

## Installation

- [**Docker**](docs/installation/install-with-docker.md)
- [**Docker Compose**](docs/installation/install-with-docker-compose.md)
- [**Helm**](docs/installation/install-with-helm.md)
- [**Standalone images**](docs/installation/install-using-standalone-images.md)
- [**Heroku**](docs/installation/install-on-heroku.md)
- [**Render**](docs/installation/install-on-render.md)
- [**Digital Ocean**](docs/installation/install-on-digital-ocean.md)
- [**AWS**](docs/installation/install-on-aws.md)
- [**Cloudron**](docs/installation/install-on-cloudron.md)
- [**Railway**](docs/installation/install-on-railway.md)

All [configuration options](docs/installation/configuration.md) are environment
variables.

## Images and CI

GitHub Actions builds, tests and publishes the images to
`ghcr.io/yorch/baserow/<image>` using only the built-in `GITHUB_TOKEN`:

- Pushes to `main`, `develop` or `master` build the production images once all tests
  pass and publish them as `<image>:ci-tested-<sha>`; pushes to `main` or `develop`
  additionally tag them `<image>:develop-latest`.
- Pushing a git tag such as `3.0.1` publishes multi-arch (amd64 and arm64) images tagged
  `3.0.1`, `3.0` and `latest` (pre-releases such as `3.0.1-rc1` only get their own tag).
- Pull requests from forks never push images.

Make the packages public in the GitHub package settings to pull them without logging
in. Details are in [docs/development/ci-cd.md](docs/development/ci-cd.md).

## Documentation

The public website is at <https://yorch.github.io/baserow/> (sources in [`site/`](./site), deployed by `.github/workflows/pages.yml`).

The documentation is inside the repository, start at [docs/index.md](./docs/index.md).
Useful entry points: the [feature overview](docs/features.md), the
[configuration reference](docs/installation/configuration.md), the
[MCP server](docs/mcp/index.md) and the [REST API](docs/apis/rest-api.md). Every
running instance also serves its API documentation at `/api/redoc/` and the OpenAPI
schema at `/api/schema.json`.

## Development environment

If you want to contribute to OpenBaserow you can setup a development environment like so:

```bash
git clone https://github.com/yorch/baserow.git
cd baserow

just dc-dev build --parallel
just dc-dev up -d
```

The OpenBaserow development environment is now running.
Visit [http://localhost:3000](http://localhost:3000) in your browser to see a working
version in development mode with hot code reloading and other dev features enabled.

More detailed instructions and more information about the development environment can be
found at [docs/development/development-environment.md](./docs/development/development-environment.md).

## Why OpenBaserow?

OpenBaserow is open source and can be self-hosted. That gives you **full data ownership**,
**no vendor lock-in**, and **room to scale**, which closed tools like Airtable can't
offer. Start with your data in a simple spreadsheet-like interface, and build your
AI agents, automations, apps, and dashboards from there.

## Licensing and upstream contributions

OpenBaserow is distributed under the MIT license (see `LICENSE`) and is derived from
[Baserow](https://github.com/baserow/baserow). Written content in `docs/` is CC BY-SA
4.0 and third-party components keep their own licenses
([THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)).

Upstream Baserow's `premium/` and `enterprise/` directories are **proprietary, not
open source**; no code from them is copied or adapted here. Every former paid feature
in this repository is an original MIT reimplementation built from the behavioural
specs in `docs/reimplementation/specs/` (see `MEMORY.md` for the history).
Contributors porting upstream fixes must only take MIT-licensed upstream code outside
`premium/`, `enterprise/` and `docs/`, and must never bring edition code or tests into
this repository. See [AGENTS.md](./AGENTS.md#licensing--upstream-porting) for the full
policy.

## Meta

Distributed under the MIT license, see `LICENSE`. OpenBaserow is derived from
[Baserow](https://github.com/baserow/baserow), created by Baserow B.V., and keeps its
copyright notice. It is an independent, unofficial fork and is not affiliated with or
endorsed by Baserow B.V.; Baserow is a trademark of Baserow B.V. Components under other
licenses (such as the Inter font and the documentation) are listed in
[THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md).

Version: 3.0.0

The repository of OpenBaserow can be found at https://github.com/yorch/baserow.

The changelog can be found [here](./changelog.md).
