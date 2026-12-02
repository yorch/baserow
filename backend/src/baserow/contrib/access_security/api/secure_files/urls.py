from django.urls import re_path

from .views import SecureFileServeDownloadView

app_name = "baserow.contrib.access_security.api.secure_files"

urlpatterns = [
    re_path(
        r"(?P<signed_data>.*)$",
        SecureFileServeDownloadView.as_view(),
        name="download",
    ),
]
