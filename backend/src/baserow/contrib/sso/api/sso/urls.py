from django.urls import include, path, re_path

from .views import (
    OAuth2CallbackView,
    OAuth2LoginView,
    SamlAcsView,
    SamlLoginUrlView,
    SamlLoginView,
)

app_name = "baserow.contrib.sso.api.sso"

saml_urls = (
    [
        re_path(r"^login/$", SamlLoginView.as_view(), name="login"),
        re_path(r"^acs/$", SamlAcsView.as_view(), name="acs"),
        re_path(r"^login-url/$", SamlLoginUrlView.as_view(), name="login_url"),
    ],
    "saml",
)

oauth2_urls = (
    [
        re_path(
            r"^login/(?P<provider_id>[0-9]+)/$",
            OAuth2LoginView.as_view(),
            name="login",
        ),
        re_path(
            r"^callback/(?P<provider_id>[0-9]+)/$",
            OAuth2CallbackView.as_view(),
            name="callback",
        ),
    ],
    "oauth2",
)

urlpatterns = [
    path("saml/", include(saml_urls)),
    path("oauth2/", include(oauth2_urls)),
]
