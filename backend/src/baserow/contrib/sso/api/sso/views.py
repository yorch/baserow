from typing import Any, Dict, List, Optional
from urllib.parse import parse_qsl, urlencode, urlparse

from django.conf import settings
from django.db import transaction
from django.http import HttpResponseRedirect

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from loguru import logger
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from baserow.api.decorators import map_exceptions
from baserow.api.exceptions import RequestBodyValidationException
from baserow.api.schemas import get_error_schema
from baserow.api.user_sources.errors import ERROR_USER_SOURCE_DOES_NOT_EXIST
from baserow.api.utils import validate_data
from baserow.contrib.sso.api.errors import ERROR_SAML_INVALID_LOGIN_REQUEST
from baserow.contrib.sso.api.sso.serializers import (
    BaseSsoLoginRequestSerializer,
    SamlLoginUrlResponseSerializer,
    SsoLoginRequestSerializer,
)
from baserow.contrib.sso.api.sso.utils import (
    SAML_ACS_EXCEPTION_MAP,
    get_sso_error_code,
    get_valid_frontend_url,
    map_sso_exceptions,
)
from baserow.contrib.sso.constants import (
    DEFAULT_REDIRECT_PATH,
    OAUTH_PROVIDER_ID_SESSION_KEY,
    SsoErrorCode,
)
from baserow.contrib.sso.exceptions import (
    AuthFlowError,
    InvalidSamlConfiguration,
    InvalidSamlRequest,
    InvalidSamlResponse,
)
from baserow.contrib.sso.models import (
    OpenIdConnectAppAuthProviderModel,
    SamlAppAuthProviderModel,
    SamlAuthProviderModel,
)
from baserow.contrib.sso.oauth2 import OAuth2FlowMixin, consume_oauth_state
from baserow.contrib.sso.saml import SamlAuthProviderHandler
from baserow.contrib.sso.utils import get_standardized_url
from baserow.core.app_auth_providers.registries import app_auth_provider_type_registry
from baserow.core.auth_provider.exceptions import AuthProviderModelNotFound
from baserow.core.auth_provider.handler import AuthProviderHandler
from baserow.core.exceptions import ApplicationDoesNotExist
from baserow.core.handler import CoreHandler
from baserow.core.user.utils import generate_session_tokens_for_user, sign_user_session
from baserow.core.user_sources.exceptions import UserSourceDoesNotExist
from baserow.core.user_sources.handler import UserSourceHandler

# The request data that is carried through the login flow and used to sign up.
FLOW_REQUEST_DATA_KEYS = (
    "language",
    "workspace_invitation_token",
    "workspace_invitation_link_slug",
)


def get_default_frontend_urls() -> List[str]:
    return [f"{settings.PUBLIC_WEB_FRONTEND_URL}{DEFAULT_REDIRECT_PATH}"]


def _login_redirect(user, original: Optional[str]) -> HttpResponseRedirect:
    """
    Sends the browser back to the frontend with the session of the user.
    """

    refresh_token = generate_session_tokens_for_user(user, include_refresh_token=True)[
        "refresh_token"
    ]
    url = get_valid_frontend_url(
        original,
        {
            "token": refresh_token,
            "user_session": sign_user_session(user.id, refresh_token),
        },
        get_default_frontend_urls(),
    )
    return HttpResponseRedirect(url)


class SsoView(APIView):
    permission_classes = (AllowAny,)
    authentication_classes = []


# -- Instance wide SAML -------------------------------------------------------------


class SamlLoginView(SsoView):
    @extend_schema(
        tags=["Auth"],
        operation_id="sso_saml_login",
        description="Redirects to the identity provider of the SAML provider that "
        "matches the email address.",
        parameters=[
            OpenApiParameter(name="email", type=OpenApiTypes.STR),
            OpenApiParameter(name="original", type=OpenApiTypes.STR),
            OpenApiParameter(name="language", type=OpenApiTypes.STR),
            OpenApiParameter(name="workspace_invitation_token", type=OpenApiTypes.STR),
            OpenApiParameter(
                name="workspace_invitation_link_slug", type=OpenApiTypes.STR
            ),
        ],
        responses={302: None},
        auth=[],
    )
    @map_sso_exceptions()
    def get(self, request: Request) -> HttpResponseRedirect:
        params = validate_data(
            SsoLoginRequestSerializer,
            request.GET.dict(),
            exception_to_raise=InvalidSamlRequest,
        )
        provider = SamlAuthProviderHandler.get_provider_for_email(params.get("email"))

        relay_state_params = {
            key: params[key] for key in FLOW_REQUEST_DATA_KEYS if key in params
        }
        relay_state = get_valid_frontend_url(
            params.get("original"), relay_state_params, get_default_frontend_urls()
        )
        acs_url = f"{settings.PUBLIC_BACKEND_URL}/api/sso/saml/acs/"
        return HttpResponseRedirect(
            SamlAuthProviderHandler.get_sign_in_url(provider, acs_url, relay_state)
        )


class SamlLoginUrlView(SsoView):
    @extend_schema(
        tags=["Auth"],
        operation_id="sso_saml_login_url",
        description="Returns the URL that starts the SAML login for the email address.",
        parameters=[
            OpenApiParameter(name="email", type=OpenApiTypes.STR),
            OpenApiParameter(name="original", type=OpenApiTypes.STR),
        ],
        responses={
            200: SamlLoginUrlResponseSerializer,
            400: get_error_schema(["ERROR_SAML_INVALID_LOGIN_REQUEST"]),
        },
        auth=[],
    )
    @map_exceptions({InvalidSamlRequest: ERROR_SAML_INVALID_LOGIN_REQUEST})
    def get(self, request: Request) -> Response:
        params = validate_data(
            SsoLoginRequestSerializer,
            request.GET.dict(),
            exception_to_raise=InvalidSamlRequest,
        )
        # Fails when there's no provider to log in with.
        SamlAuthProviderHandler.get_provider_for_email(params.get("email"))

        query = urlencode(params)
        return Response(
            {
                "redirect_url": f"{settings.PUBLIC_BACKEND_URL}/api/sso/saml/login/"
                f"?{query}"
            }
        )


def get_relay_state_request_data(relay_state: str) -> Dict[str, Any]:
    """
    Reads the data of the login request from the query of the RelayState.

    :raises RequestBodyValidationException: When the data isn't valid.
    """

    query = dict(parse_qsl(urlparse(relay_state).query))
    data = {key: query[key] for key in FLOW_REQUEST_DATA_KEYS if key in query}
    return validate_data(SsoLoginRequestSerializer, data)


class SamlAcsView(SsoView):
    @extend_schema(
        tags=["Auth"],
        operation_id="sso_saml_acs",
        description="Receives the response of the identity provider, logs the user in "
        "and redirects to the frontend.",
        responses={302: None},
        auth=[],
    )
    @map_sso_exceptions(extra_map=SAML_ACS_EXCEPTION_MAP)
    def post(self, request: Request) -> HttpResponseRedirect:
        saml_response = request.data.get("SAMLResponse")
        relay_state = request.data.get("RelayState") or ""
        if not saml_response or not isinstance(saml_response, str):
            raise InvalidSamlResponse()

        with transaction.atomic():
            provider = SamlAuthProviderHandler.get_provider_from_saml_response(
                saml_response
            )
            request_data = get_relay_state_request_data(relay_state)
            acs_url = f"{settings.PUBLIC_BACKEND_URL}/api/sso/saml/acs/"
            user_info = SamlAuthProviderHandler.get_user_info_from_response(
                provider, saml_response, acs_url, request_data
            )
            user, _ = provider.get_type().get_or_create_user_and_sign_in(
                provider, user_info
            )
            SamlAuthProviderHandler.mark_verified(provider)

        return _login_redirect(user, relay_state)


# -- Instance wide OAuth2 -----------------------------------------------------------


def _get_oauth2_provider(provider_id: int):
    provider = AuthProviderHandler.get_auth_provider_by_id(provider_id)
    if not provider.enabled or not isinstance(provider.get_type(), OAuth2FlowMixin):
        raise AuthProviderModelNotFound()
    return provider


class OAuth2LoginView(SsoView):
    @extend_schema(
        tags=["Auth"],
        operation_id="sso_oauth2_login",
        description="Redirects to the authorization page of the OAuth2 provider.",
        responses={302: None},
        auth=[],
    )
    @map_sso_exceptions()
    def get(self, request: Request, provider_id: int) -> HttpResponseRedirect:
        provider = _get_oauth2_provider(provider_id)
        params = validate_data(
            SsoLoginRequestSerializer,
            request.GET.dict(),
            exception_to_raise=AuthFlowError,
        )
        params.pop("email", None)
        url = provider.get_type().get_authorization_url(
            provider, request.session, params
        )
        return HttpResponseRedirect(url)


class OAuth2CallbackView(SsoView):
    @extend_schema(
        tags=["Auth"],
        operation_id="sso_oauth2_callback",
        description="Receives the user back from the OAuth2 provider, logs them in "
        "and redirects to the frontend.",
        responses={302: None},
        auth=[],
    )
    @map_sso_exceptions()
    def get(self, request: Request, provider_id: int) -> HttpResponseRedirect:
        provider = _get_oauth2_provider(provider_id)
        request_data = consume_oauth_state(
            request.session, provider, request.GET.get("state")
        )
        code = request.GET.get("code")
        if not code:
            raise AuthFlowError()

        with transaction.atomic():
            user_info = provider.get_type().get_user_info(provider, code, request_data)
            user, _ = provider.get_type().get_or_create_user_and_sign_in(
                provider, user_info
            )
        return _login_redirect(user, request_data.get("original"))


# -- Application SSO ------------------------------------------------------------------


def get_application_frontend_urls(user_source) -> List[str]:
    application = user_source.application.specific
    return application.get_type().get_application_urls(application)


def application_error_redirect(
    user_source,
    provider_type_name: str,
    error_code: SsoErrorCode,
    original: Optional[str] = None,
) -> HttpResponseRedirect:
    """
    Sends the browser back to the application with the reason the login failed.
    """

    provider_type = app_auth_provider_type_registry.get(provider_type_name)
    urls = get_application_frontend_urls(user_source)
    url = get_valid_frontend_url(
        original,
        {
            provider_type.get_callback_error_query_param_name(
                user_source.id
            ): error_code.value
        },
        urls,
        allow_any_path=False,
    )
    return HttpResponseRedirect(url)


def application_success_redirect(
    user_source, provider_type_name: str, refresh_token, original: Optional[str]
) -> HttpResponseRedirect:
    provider_type = app_auth_provider_type_registry.get(provider_type_name)
    url = get_valid_frontend_url(
        original,
        {
            provider_type.get_callback_token_query_param_name(user_source.id): str(
                refresh_token
            )
        },
        get_application_frontend_urls(user_source),
        allow_any_path=False,
    )
    return HttpResponseRedirect(url)


def _get_user_source_by_uid(user_source_uid: str):
    return UserSourceHandler().get_user_source_by_uid(user_source_uid)


def _error_code_or_raise(exc: Exception, extra_map=None) -> SsoErrorCode:
    code = get_sso_error_code(exc, extra_map)
    if code is None:
        raise exc
    logger.info("Application SSO flow failed with {}: {!r}", code.value, exc)
    return code


class UserSourceSamlLoginView(SsoView):
    @extend_schema(
        tags=["User sources"],
        operation_id="user_source_sso_saml_login",
        description="Redirects to the identity provider of the SAML provider of the "
        "user source that matches the email address.",
        responses={
            302: None,
            404: get_error_schema(["ERROR_USER_SOURCE_DOES_NOT_EXIST"]),
        },
        auth=[],
    )
    @map_exceptions({UserSourceDoesNotExist: ERROR_USER_SOURCE_DOES_NOT_EXIST})
    def get(self, request: Request, user_source_uid: str) -> HttpResponseRedirect:
        user_source = _get_user_source_by_uid(user_source_uid)
        params = request.GET.dict()
        original = params.pop("original", None)
        email = params.pop("email", None)

        try:
            data = validate_data(
                BaseSsoLoginRequestSerializer,
                {"email": email} if email else {},
                exception_to_raise=InvalidSamlRequest,
            )
            provider = SamlAuthProviderHandler.get_provider_for_email(
                data.get("email"),
                base_queryset=SamlAppAuthProviderModel.objects.filter(
                    user_source=user_source
                ),
            )
            relay_state = get_valid_frontend_url(
                original,
                params,
                get_application_frontend_urls(user_source),
                allow_any_path=False,
            )
            acs_url = f"{settings.PUBLIC_BACKEND_URL}/api/user-source/sso/saml/acs/"
            return HttpResponseRedirect(
                SamlAuthProviderHandler.get_sign_in_url(provider, acs_url, relay_state)
            )
        except (InvalidSamlRequest, InvalidSamlConfiguration) as exc:
            return application_error_redirect(
                user_source,
                "saml",
                _error_code_or_raise(exc),
                original,
            )


class UserSourceSamlAcsView(SsoView):
    @extend_schema(
        tags=["User sources"],
        operation_id="user_source_sso_saml_acs",
        description="Receives the response of the identity provider, logs the "
        "application user in and redirects back to the application.",
        responses={302: None},
        auth=[],
    )
    @map_exceptions(
        {
            InvalidSamlRequest: ERROR_SAML_INVALID_LOGIN_REQUEST,
            InvalidSamlResponse: ERROR_SAML_INVALID_LOGIN_REQUEST,
            InvalidSamlConfiguration: ERROR_SAML_INVALID_LOGIN_REQUEST,
            ApplicationDoesNotExist: ERROR_SAML_INVALID_LOGIN_REQUEST,
        }
    )
    def post(self, request: Request) -> HttpResponseRedirect:
        saml_response = request.data.get("SAMLResponse")
        relay_state = request.data.get("RelayState") or ""
        if not saml_response or not isinstance(saml_response, str) or not relay_state:
            raise InvalidSamlResponse()

        application = CoreHandler().get_application_for_url(relay_state)
        if application is None:
            raise InvalidSamlRequest()

        provider = SamlAuthProviderHandler.get_provider_from_saml_response(
            saml_response,
            base_queryset=SamlAppAuthProviderModel.objects.filter(
                user_source__application=application
            ).select_related("user_source"),
        )
        user_source = provider.user_source.specific

        try:
            with transaction.atomic():
                request_data = get_relay_state_request_data(relay_state)
                acs_url = f"{settings.PUBLIC_BACKEND_URL}/api/user-source/sso/saml/acs/"
                user_info = SamlAuthProviderHandler.get_user_info_from_response(
                    provider, saml_response, acs_url, request_data
                )
                user, _ = provider.get_type().get_or_create_user_and_sign_in(
                    provider, user_info
                )
                SamlAuthProviderHandler.mark_verified(provider)
        except RequestBodyValidationException as exc:
            return application_error_redirect(
                user_source,
                "saml",
                _error_code_or_raise(exc, SAML_ACS_EXCEPTION_MAP),
                relay_state,
            )
        except Exception as exc:
            return application_error_redirect(
                user_source,
                "saml",
                _error_code_or_raise(exc, SAML_ACS_EXCEPTION_MAP),
                relay_state,
            )

        return application_success_redirect(
            user_source, "saml", user.get_refresh_token(), relay_state
        )


class UserSourceOidcLoginView(SsoView):
    @extend_schema(
        tags=["User sources"],
        operation_id="user_source_sso_oidc_login",
        description="Redirects to the authorization page of the OpenID Connect "
        "provider of the user source.",
        parameters=[
            OpenApiParameter(
                name="iss",
                type=OpenApiTypes.STR,
                description="The base URL of the provider.",
            ),
        ],
        responses={
            302: None,
            404: get_error_schema(["ERROR_USER_SOURCE_DOES_NOT_EXIST"]),
        },
        auth=[],
    )
    @map_exceptions({UserSourceDoesNotExist: ERROR_USER_SOURCE_DOES_NOT_EXIST})
    def get(self, request: Request, user_source_uid: str) -> HttpResponseRedirect:
        user_source = _get_user_source_by_uid(user_source_uid)
        params = request.GET.dict()
        original = params.pop("original", None)
        issuer = params.pop("iss", None)
        request_data = {
            key: params[key] for key in FLOW_REQUEST_DATA_KEYS if key in params
        }
        if original:
            request_data["original"] = original

        try:
            if not issuer:
                raise AuthProviderModelNotFound()
            standardized_issuer = get_standardized_url(issuer)
            provider = next(
                (
                    candidate
                    for candidate in OpenIdConnectAppAuthProviderModel.objects.filter(
                        user_source=user_source, enabled=True
                    )
                    if get_standardized_url(candidate.base_url) == standardized_issuer
                ),
                None,
            )
            if provider is None:
                raise AuthProviderModelNotFound()

            url = provider.get_type().get_authorization_url(
                provider, request.session, request_data
            )
            request.session[OAUTH_PROVIDER_ID_SESSION_KEY] = provider.id
            return HttpResponseRedirect(url)
        except Exception as exc:
            return application_error_redirect(
                user_source, "openid_connect", _error_code_or_raise(exc), original
            )


class UserSourceOidcCallbackView(SsoView):
    @extend_schema(
        tags=["User sources"],
        operation_id="user_source_sso_oidc_callback",
        description="Receives the user back from the OpenID Connect provider, logs "
        "the application user in and redirects back to the application.",
        responses={
            302: None,
            404: get_error_schema(["ERROR_USER_SOURCE_DOES_NOT_EXIST"]),
        },
        auth=[],
    )
    @map_exceptions({UserSourceDoesNotExist: ERROR_USER_SOURCE_DOES_NOT_EXIST})
    def get(self, request: Request, user_source_uid: str) -> HttpResponseRedirect:
        user_source = _get_user_source_by_uid(user_source_uid)
        original = None

        try:
            provider_id = request.session.get(OAUTH_PROVIDER_ID_SESSION_KEY)
            provider = (
                OpenIdConnectAppAuthProviderModel.objects.filter(
                    id=provider_id, user_source=user_source, enabled=True
                ).first()
                if provider_id
                else None
            )
            if provider is None:
                raise AuthProviderModelNotFound()

            request_data = consume_oauth_state(
                request.session, provider, request.GET.get("state")
            )
            request.session.pop(OAUTH_PROVIDER_ID_SESSION_KEY, None)
            original = request_data.get("original")

            code = request.GET.get("code")
            if not code:
                raise AuthFlowError()

            with transaction.atomic():
                user_info = provider.get_type().get_user_info(
                    provider, code, request_data
                )
                user, _ = provider.get_type().get_or_create_user_and_sign_in(
                    provider, user_info
                )
        except Exception as exc:
            return application_error_redirect(
                user_source, "openid_connect", _error_code_or_raise(exc), original
            )

        return application_success_redirect(
            user_source, "openid_connect", user.get_refresh_token(), original
        )
