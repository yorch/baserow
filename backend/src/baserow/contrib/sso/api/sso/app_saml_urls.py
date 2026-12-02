from django.urls import re_path

from .views import UserSourceSamlAcsView, UserSourceSamlLoginView

app_name = "baserow.contrib.sso.api.sso.app_saml"

urlpatterns = [
    re_path(
        r"^(?P<user_source_uid>[^/]+)/sso/saml/login/$",
        UserSourceSamlLoginView.as_view(),
        name="login",
    ),
    re_path(
        r"^sso/saml/acs/$",
        UserSourceSamlAcsView.as_view(),
        name="acs",
    ),
]
