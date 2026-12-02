# Fresh installs only

This fork of Baserow only supports **fresh installs**. It cannot upgrade a database that
was created by an upstream Baserow installation that had the premium or enterprise
plugins enabled (`baserow_premium` or `baserow_enterprise` in
`BASEROW_BUILT_IN_PLUGINS`).

The features that used to be paid (kanban, calendar and timeline views, row comments, the
AI field, dashboard charts, data sync types and so on) are rebuilt as regular apps with
their own database tables and content types. They do not take over the tables or
content types of the old plugins, so migrating such a database in place would leave the
data of those features orphaned.

To protect you from that, `manage.py migrate` (and therefore the Docker entrypoint
when `MIGRATE_ON_STARTUP=true`) stops with an error before changing anything when the
`django_migrations` table contains rows for `baserow_premium` or `baserow_enterprise`.

## Moving data from an upstream installation

1. In the old installation, export the workspace applications (databases, application
   builder, dashboards, automations) with the workspace export, or export the tables you
   need to CSV/JSON.
2. Start this fork with an empty database.
3. Import the exported files into a workspace of the new installation.

Features without an equivalent in the core export format (for example comments and the
contents of premium-only field types) are not carried over.
