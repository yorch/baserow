from urllib.parse import parse_qs, urlparse

from django.test.utils import override_settings

import pytest

from baserow.contrib.sso.api.sso.utils import (
    get_login_error_url,
    get_sso_error_code,
    get_valid_frontend_url,
    is_sso_callback_param,
)
from baserow.contrib.sso.constants import SsoErrorCode
from baserow.contrib.sso.exceptions import InvalidSamlConfiguration, InvalidSamlResponse
from baserow.contrib.sso.utils import get_standardized_url
from baserow.core.auth_provider.exceptions import DifferentAuthProvider

DEFAULT = ["https://baserow.example.com/all-workspaces"]
APP_URLS = [
    "https://app.example.com/shop",
    "https://preview.example.com/builder/preview/1/",
]


def test_relative_urls_are_resolved_against_the_default_frontend():
    assert (
        get_valid_frontend_url("/workspace/1/table/2", None, DEFAULT)
        == "https://baserow.example.com/workspace/1/table/2"
    )
    assert (
        get_valid_frontend_url("workspace/1", None, DEFAULT)
        == "https://baserow.example.com/workspace/1"
    )


def test_missing_or_empty_url_uses_the_default():
    assert get_valid_frontend_url(None, None, DEFAULT) == DEFAULT[0]
    assert get_valid_frontend_url("", None, DEFAULT) == DEFAULT[0]


def test_absolute_url_of_the_allowed_host_is_accepted():
    assert (
        get_valid_frontend_url(
            "https://baserow.example.com/database/1?a=b#frag", None, DEFAULT
        )
        == "https://baserow.example.com/database/1?a=b#frag"
    )


@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example.org/steal",
        "//evil.example.org/steal",
        "https://baserow.example.com.evil.example.org/",
        "https://user@baserow.example.com/",
        "https://baserow.example.com@evil.example.org/",
        "https://baserow.example.com:8443/",
        "http://baserow.example.com/all-workspaces",
        "javascript:alert(1)",
        "ftp://baserow.example.com/",
        "https://baserow.example.com\\@evil.example.org/",
        "/\\evil.example.org",
        "https://baserow.example.com/\nSet-Cookie: a=b",
        "https://baserow.example.com:notaport/",
    ],
)
def test_unsafe_urls_fall_back_to_the_default(url):
    assert get_valid_frontend_url(url, None, DEFAULT) == DEFAULT[0]


def test_http_default_accepts_https_requests_but_not_the_other_way_around():
    http_default = ["http://localhost:3000/all-workspaces"]
    assert (
        get_valid_frontend_url("http://localhost:3000/a", None, http_default)
        == "http://localhost:3000/a"
    )
    assert (
        get_valid_frontend_url("https://localhost:3000/a", None, http_default)
        == "http://localhost:3000/a"
    )


def test_default_ports_are_equivalent():
    assert (
        get_valid_frontend_url("https://baserow.example.com:443/a", None, DEFAULT)
        == "https://baserow.example.com/a"
    )


def test_empty_path_uses_the_path_of_the_allowed_url():
    assert (
        get_valid_frontend_url("https://baserow.example.com", None, DEFAULT)
        == "https://baserow.example.com/all-workspaces"
    )


def test_query_params_are_added_and_replace_existing_ones():
    url = get_valid_frontend_url(
        "/page?keep=1&token=old", {"token": "new", "other": "x"}, DEFAULT
    )
    query = parse_qs(urlparse(url).query)
    assert query == {"keep": ["1"], "token": ["new"], "other": ["x"]}


def test_none_query_params_are_skipped():
    url = get_valid_frontend_url("/page", {"a": None, "b": "1"}, DEFAULT)
    assert parse_qs(urlparse(url).query) == {"b": ["1"]}


@pytest.mark.django_db
def test_callback_parameters_cannot_be_forged_through_the_requested_url():
    url = get_valid_frontend_url(
        "/page?user_source_saml_token__1=forged&saml_error__2=x&"
        "user_source_oidc_token__3=y&oidc_error__4=z&normal=1",
        {"token": "real"},
        DEFAULT,
    )
    assert parse_qs(urlparse(url).query) == {"normal": ["1"], "token": ["real"]}


@pytest.mark.django_db
def test_callback_parameters_set_by_the_flow_are_kept():
    url = get_valid_frontend_url(
        "/page", {"user_source_saml_token__1": "real"}, DEFAULT
    )
    assert parse_qs(urlparse(url).query) == {"user_source_saml_token__1": ["real"]}


@pytest.mark.django_db
def test_is_sso_callback_param():
    for name in (
        "user_source_saml_token__1",
        "saml_error__12",
        "user_source_oidc_token__3",
        "oidc_error__3",
    ):
        assert is_sso_callback_param(name)
    for name in ("token", "error", "original", "user_source_other"):
        assert not is_sso_callback_param(name)


def test_application_urls_accept_every_allowed_host():
    assert (
        get_valid_frontend_url(
            "https://preview.example.com/builder/preview/1/page",
            None,
            APP_URLS,
            allow_any_path=False,
        )
        == "https://preview.example.com/builder/preview/1/page"
    )
    assert (
        get_valid_frontend_url(
            "https://app.example.com/shop/cart?x=1",
            None,
            APP_URLS,
            allow_any_path=False,
        )
        == "https://app.example.com/shop/cart?x=1"
    )


def test_application_urls_reset_a_path_outside_the_application():
    assert (
        get_valid_frontend_url(
            "https://app.example.com/other/page?x=1#f",
            None,
            APP_URLS,
            allow_any_path=False,
        )
        == "https://app.example.com/shop"
    )
    # A path that only shares the characters with the prefix isn't below it.
    assert (
        get_valid_frontend_url(
            "https://app.example.com/shopping", None, APP_URLS, allow_any_path=False
        )
        == "https://app.example.com/shop"
    )
    assert (
        get_valid_frontend_url(
            "https://evil.example.org/shop", None, APP_URLS, allow_any_path=False
        )
        == "https://app.example.com/shop"
    )


def test_application_relative_urls_follow_the_default_application_url():
    assert (
        get_valid_frontend_url(
            "/shop/cart", None, APP_URLS, allow_any_path=False
        )
        == "https://app.example.com/shop/cart"
    )
    assert (
        get_valid_frontend_url("/elsewhere", None, APP_URLS, allow_any_path=False)
        == "https://app.example.com/shop"
    )


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://example.com:443/", "https://example.com"),
        ("http://example.com:80/a/", "http://example.com/a"),
        ("http://example.com:8080//", "http://example.com:8080"),
        ("https://Example.com/a/b", "https://example.com/a/b"),
        ("https://example.com", "https://example.com"),
        ("https://example.com/a", "https://example.com/a"),
    ],
)
def test_get_standardized_url(url, expected):
    assert get_standardized_url(url) == expected


def test_sso_error_codes():
    assert get_sso_error_code(DifferentAuthProvider()) == SsoErrorCode.DIFFERENT_PROVIDER
    assert (
        get_sso_error_code(InvalidSamlConfiguration())
        == SsoErrorCode.INVALID_SAML_REQUEST
    )
    assert (
        get_sso_error_code(
            InvalidSamlConfiguration(),
            {InvalidSamlConfiguration: SsoErrorCode.INVALID_SAML_RESPONSE},
        )
        == SsoErrorCode.INVALID_SAML_RESPONSE
    )
    assert (
        get_sso_error_code(InvalidSamlResponse()) == SsoErrorCode.INVALID_SAML_RESPONSE
    )
    assert get_sso_error_code(ValueError()) is None


@override_settings(PUBLIC_WEB_FRONTEND_URL="https://baserow.example.com")
def test_login_error_url():
    assert (
        get_login_error_url(SsoErrorCode.AUTH_FLOW_ERROR)
        == "https://baserow.example.com/login/error?error=errorAuthFlowError"
    )
