from django.urls import include, path

from baserow.core.registries import Plugin


class AccessSecurityPlugin(Plugin):
    type = "access_security"

    def get_api_urls(self):
        from .api.audit_log import urls as audit_log_urls
        from .api.field_permissions import urls as field_permissions_urls
        from .api.secure_files import urls as secure_files_urls

        return [
            path(
                "field-permissions/",
                include(field_permissions_urls, namespace=f"{self.type}_fields"),
            ),
            path(
                "audit-log/",
                include(audit_log_urls, namespace=f"{self.type}_audit_log"),
            ),
            # The same views for the admin pages of the instance.
            path(
                "admin/audit-log/",
                include(audit_log_urls, namespace=f"{self.type}_admin_audit_log"),
            ),
            path(
                "secure-files/",
                include(secure_files_urls, namespace=f"{self.type}_files"),
            ),
        ]
