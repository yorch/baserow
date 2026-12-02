import functools
from typing import Any, Callable, Dict, Iterable, Optional, Type
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from django.conf import settings
from django.http import HttpResponseRedirect

from loguru import logger

from baserow.api.exceptions import RequestBodyValidationException
from baserow.contrib.sso.constants import (
    DEFAULT_REDIRECT_PATH,
    LOGIN_ERROR_PATH,
    SAML_LOGIN_PATH,
    SsoErrorCode,
)
from baserow.contrib.sso.exceptions import (
    AuthFlowError,
    InvalidSamlConfiguration,
    InvalidSamlRequest,
    InvalidSamlResponse,
)
from baserow.core.auth_provider.exceptions import (
    AuthProviderModelNotFound,
    DifferentAuthProvider,
    UnverifiedEmailFromProvider,
)
from baserow.core.exceptions import (
    WorkspaceInvitationEmailMismatch,
    WorkspaceInvitationLinkDoesNotExist,
)
from baserow.core.user.exceptions import DeactivatedUserException, DisabledSignupError

DEFAULT_PORTS = {"http": 80, "https": 443}

SSO_EXCEPTION_MAP: Dict[Type[Exception], SsoErrorCode] = {
    InvalidSamlRequest: SsoErrorCode.INVALID_SAML_REQUEST,
    InvalidSamlConfiguration: SsoErrorCode.INVALID_SAML_REQUEST,
    InvalidSamlResponse: SsoErrorCode.INVALID_SAML_RESPONSE,
    DeactivatedUserException: SsoErrorCode.USER_DEACTIVATED,
    DifferentAuthProvider: SsoErrorCode.DIFFERENT_PROVIDER,
    UnverifiedEmailFromProvider: SsoErrorCode.UNVERIFIED_EMAIL,
    WorkspaceInvitationEmailMismatch: SsoErrorCode.WORKSPACE_INVITATION_EMAIL_MISMATCH,
    WorkspaceInvitationLinkDoesNotExist: SsoErrorCode.INVITATION_LINK_INVALID,
    DisabledSignupError: SsoErrorCode.SIGNUP_DISABLED,
    AuthProviderModelNotFound: SsoErrorCode.PROVIDER_DOES_NOT_EXIST,
    AuthFlowError: SsoErrorCode.AUTH_FLOW_ERROR,
}

# The mapping of the endpoint that receives the SAML response, where a bad
# configuration is a bad response.
SAML_ACS_EXCEPTION_MAP: Dict[Type[Exception], SsoErrorCode] = {
    InvalidSamlConfiguration: SsoErrorCode.INVALID_SAML_RESPONSE,
    RequestBodyValidationException: SsoErrorCode.INVALID_SAML_RESPONSE,
}


def get_sso_error_code(
    exc: Exception,
    extra_map: Optional[Dict[Type[Exception], SsoErrorCode]] = None,
) -> Optional[SsoErrorCode]:
    """
    :param exc: The exception raised by an SSO flow.
    :param extra_map: A mapping that takes precedence over the default one.
    :return: The error code to show the user, or `None` when the exception isn't
        one the flows know.
    """

    for mapping in (extra_map or {}, SSO_EXCEPTION_MAP):
        for exc_class, code in mapping.items():
            if isinstance(exc, exc_class):
                return code
    return None


def get_login_error_url(error_code: SsoErrorCode | str) -> str:
    """
    :param error_code: The error to show.
    :return: The URL of the frontend page that explains a failed SSO login.
    """

    code = error_code.value if isinstance(error_code, SsoErrorCode) else error_code
    return get_valid_frontend_url(
        LOGIN_ERROR_PATH, {"error": code}, [settings.PUBLIC_WEB_FRONTEND_URL]
    )


def map_sso_exceptions(
    extra_map: Optional[Dict[Type[Exception], SsoErrorCode]] = None,
    on_error: Optional[Callable[..., HttpResponseRedirect]] = None,
):
    """
    Decorator for the views of the user facing SSO flows. They never answer with
    JSON: the known exceptions become a redirect that tells the frontend what went
    wrong.

    :param extra_map: A mapping of exceptions to error codes that takes precedence
        over the default one.
    :param on_error: Called as `on_error(error_code, exc, view, request, *args,
        **kwargs)` to build the response instead of redirecting to the login error
        page.
    """

    def decorator(func):
        @functools.wraps(func)
        def wrapper(view, request, *args, **kwargs):
            try:
                return func(view, request, *args, **kwargs)
            except Exception as exc:
                code = get_sso_error_code(exc, extra_map)
                if code is None:
                    raise
                logger.info("SSO flow failed with {}: {!r}", code.value, exc)
                if on_error is not None:
                    return on_error(code, exc, view, request, *args, **kwargs)
                return HttpResponseRedirect(get_login_error_url(code))

        return wrapper

    return decorator


def is_sso_callback_param(name: str) -> bool:
    """
    :param name: The name of a query parameter.
    :return: Whether the parameter is one an application login flow uses to give the
        frontend the result of a login. They must never be accepted from a request.
    """

    from baserow.core.app_auth_providers.registries import (
        app_auth_provider_type_registry,
    )

    return any(
        provider_type.is_callback_query_param(name)
        for provider_type in app_auth_provider_type_registry.get_all()
    )


def _is_unsafe(url: str) -> bool:
    return "\\" in url or any(ord(char) < 32 or ord(char) == 127 for char in url)


def _port_of(parsed) -> Optional[int]:
    try:
        return parsed.port or DEFAULT_PORTS.get(parsed.scheme)
    except ValueError:
        return None


def _path_is_under(path: str, prefix: str) -> bool:
    prefix = prefix.rstrip("/")
    return not prefix or path == prefix or path.startswith(prefix + "/")


def get_valid_frontend_url(
    requested_url: Optional[str],
    query_params: Optional[Dict[str, Any]] = None,
    default_frontend_urls: Optional[Iterable[str]] = None,
    allow_any_path: bool = True,
) -> str:
    """
    Builds the URL the browser is sent back to after a login, making sure that a
    request can't turn the redirect into an open redirect or forge a login result.

    :param requested_url: The URL the request asked to return to. Relative URLs are
        resolved against the first allowed URL.
    :param query_params: Parameters that are added to the URL, replacing the ones
        with the same name.
    :param default_frontend_urls: The frontend URLs that may be redirected to. The
        first one is used when the requested URL isn't acceptable.
    :param allow_any_path: When `False` the requested URL must be below the path of
        the allowed URL it belongs to, otherwise its path is reset.
    :return: A URL that is safe to redirect to.
    """

    allowed_urls = [
        urlparse(url)
        for url in (
            default_frontend_urls
            if default_frontend_urls is not None
            else [f"{settings.PUBLIC_WEB_FRONTEND_URL}{DEFAULT_REDIRECT_PATH}"]
        )
    ]
    default = allowed_urls[0]

    def default_result():
        return default.scheme, default.netloc, default.path, "", "", ""

    scheme, netloc, path, params, query, fragment = default_result()
    allowed = default

    if requested_url and not _is_unsafe(requested_url):
        try:
            requested = urlparse(requested_url.strip())
            requested_port = _port_of(requested)
            has_userinfo = "@" in requested.netloc
        except ValueError:
            requested = None
            has_userinfo = True

        if requested is not None and not has_userinfo:
            if not requested.scheme and not requested.netloc:
                # Relative URL, it stays on the default frontend.
                relative_path = requested.path
                if relative_path and not relative_path.startswith("/"):
                    relative_path = "/" + relative_path
                path = relative_path or default.path
                params, query, fragment = (
                    requested.params,
                    requested.query,
                    requested.fragment,
                )
            elif requested.scheme in ("http", "https") and requested.hostname:
                matching = next(
                    (
                        url
                        for url in allowed_urls
                        if url.hostname == requested.hostname
                        and _port_of(url) == requested_port
                    ),
                    None,
                )
                downgrade = (
                    matching is not None
                    and matching.scheme == "https"
                    and requested.scheme != "https"
                )
                if matching is not None and not downgrade:
                    allowed = matching
                    scheme, netloc = matching.scheme, matching.netloc
                    path = requested.path or matching.path
                    params, query, fragment = (
                        requested.params,
                        requested.query,
                        requested.fragment,
                    )

    if not allow_any_path and not _path_is_under(path, allowed.path):
        path, params, query, fragment = allowed.path, "", "", ""

    # A request must not be able to pass a login result on its own.
    kept_params = [
        (name, value)
        for name, value in parse_qsl(query, keep_blank_values=True)
        if not is_sso_callback_param(name)
    ]
    if query_params:
        replaced = {name for name in query_params}
        kept_params = [(n, v) for n, v in kept_params if n not in replaced]
        kept_params += [(n, v) for n, v in query_params.items() if v is not None]

    return urlunparse(
        (scheme, netloc, path, params, urlencode(kept_params, doseq=True), fragment)
    )


def get_saml_login_page_url() -> str:
    """
    :return: The URL of the frontend page that asks for the email to log in with.
    """

    return f"{settings.PUBLIC_WEB_FRONTEND_URL}{SAML_LOGIN_PATH}"
