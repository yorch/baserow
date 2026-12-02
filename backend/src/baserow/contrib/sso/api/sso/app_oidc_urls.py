from django.urls import re_path

from .views import UserSourceOidcCallbackView, UserSourceOidcLoginView

app_name = "baserow.contrib.sso.api.sso.app_oidc"

urlpatterns = [
    re_path(
        r"^(?P<user_source_uid>[^/]+)/sso/oauth2/openid_connect/login/$",
        UserSourceOidcLoginView.as_view(),
        name="login",
    ),
    re_path(
        r"^(?P<user_source_uid>[^/]+)/sso/oauth2/openid_connect/callback/$",
        UserSourceOidcCallbackView.as_view(),
        name="callback",
    ),
]
