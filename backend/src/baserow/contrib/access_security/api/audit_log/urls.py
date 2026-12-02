from django.urls import re_path

from .views import (
    AuditLogActionTypesView,
    AuditLogActorsView,
    AuditLogExportView,
    AuditLogView,
)

app_name = "baserow.contrib.access_security.api.audit_log"

urlpatterns = [
    re_path(r"actors/$", AuditLogActorsView.as_view(), name="actors"),
    re_path(r"action-types/$", AuditLogActionTypesView.as_view(), name="action_types"),
    re_path(r"export/$", AuditLogExportView.as_view(), name="export"),
    re_path(r"$", AuditLogView.as_view(), name="list"),
]
