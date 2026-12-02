from django.urls import re_path

from .views import FieldPermissionSubjectOptionsView, FieldPermissionsView

app_name = "baserow.contrib.access_security.api.field_permissions"

urlpatterns = [
    re_path(
        r"(?P<field_id>[0-9]+)/$", FieldPermissionsView.as_view(), name="permissions"
    ),
    re_path(
        r"(?P<field_id>[0-9]+)/subjects/$",
        FieldPermissionSubjectOptionsView.as_view(),
        name="subjects",
    ),
]
