import json
import secrets
from typing import Any, Dict, Optional

from django.conf import settings

import jwt
import requests
from loguru import logger
from requests_oauthlib import OAuth2Session
from requests_oauthlib.compliance_fixes import facebook_compliance_fix

from baserow.contrib.sso.constants import (
    OAUTH_REQUEST_DATA_SESSION_KEY,
    OAUTH_SESSION_MAX_BYTES,
    OAUTH_STATE_PROVIDER_SESSION_KEY,
    OAUTH_STATE_SESSION_KEY,
)
from baserow.contrib.sso.exceptions import AuthFlowError, InvalidProviderUrl
from baserow.contrib.sso.utils import (
    SSO_REQUEST_TIMEOUT_SECONDS,
    enforce_sso_ssrf_protection,
    get_sso_request_function,
)
from baserow.core.auth_provider.types import UserInfo
from baserow.core.cache import global_cache
from baserow.core.user.utils import normalize_email_address

JWKS_CACHE_SECONDS = 60 * 60


def get_provider_marker(provider) -> str:
    """
    The instance wide and the application providers live in separate tables, so an id
    alone can't tell which provider a stored state was issued for.
    """

    return f"{provider._meta.label_lower}:{provider.id}"


def store_oauth_state(
    session, provider, state: str, request_data: Optional[Dict[str, Any]] = None
) -> None:
    """
    Remembers, in the session of the browser, the state sent to the provider and the
    data of the login request, to continue with them when the browser returns.

    :param session: The Django session of the request.
    :param provider: The provider the state was issued for.
    :param state: The random state sent to the provider.
    :param request_data: The data of the login request. When keeping the
        `original` URL would grow the cookie too big, it's dropped.
    """

    request_data = dict(request_data or {})
    marker = get_provider_marker(provider)

    def size_of(data):
        return len(json.dumps(data)) + len(state) + len(marker)

    if size_of(request_data) > OAUTH_SESSION_MAX_BYTES and "original" in request_data:
        logger.warning(
            "The original URL of the SSO login is too large for the session, "
            "ignoring it."
        )
        request_data.pop("original")

    session[OAUTH_STATE_SESSION_KEY] = state
    session[OAUTH_STATE_PROVIDER_SESSION_KEY] = marker
    session[OAUTH_REQUEST_DATA_SESSION_KEY] = json.dumps(request_data)


def consume_oauth_state(session, provider, state: Optional[str]) -> Dict[str, Any]:
    """
    Checks that the state the provider returned is the one issued for the provider,
    and consumes it. A failed check leaves what is stored untouched.

    :param session: The Django session of the request.
    :param provider: The provider the browser returned from.
    :param state: The state in the callback request.
    :raises AuthFlowError: When the state is missing or doesn't match.
    :return: The data of the login request that was stored with the state.
    """

    stored_state = session.get(OAUTH_STATE_SESSION_KEY)
    stored_marker = session.get(OAUTH_STATE_PROVIDER_SESSION_KEY)
    if (
        not state
        or not stored_state
        or not secrets.compare_digest(str(stored_state), str(state))
        or stored_marker != get_provider_marker(provider)
    ):
        raise AuthFlowError()

    session.pop(OAUTH_STATE_SESSION_KEY, None)
    session.pop(OAUTH_STATE_PROVIDER_SESSION_KEY, None)
    raw_data = session.pop(OAUTH_REQUEST_DATA_SESSION_KEY, None)
    try:
        return json.loads(raw_data) if raw_data else {}
    except ValueError:
        return {}


class OAuth2FlowMixin:
    """
    The authorization code flow shared by the OAuth2 and OpenID Connect providers,
    for providers of the instance and of an application.
    """

    scope: str = ""
    """The scope to request, as a space or comma separated string."""

    guards_configurable_urls: bool = False
    """Whether the URLs are configured by an admin and so must be protected from SSRF."""

    def get_authorization_endpoint(self, instance) -> str:
        raise NotImplementedError()

    def get_token_endpoint(self, instance) -> str:
        raise NotImplementedError()

    def get_callback_url(self, instance) -> str:
        raise NotImplementedError()

    def get_client_id(self, instance) -> str:
        return instance.client_id

    def get_client_secret(self, instance) -> str:
        return instance.secret

    def parse_user_info(
        self, instance, oauth_session: OAuth2Session, token: Dict[str, Any]
    ) -> UserInfo:
        """
        Reads the user from the provider once the token is fetched.

        :raises AuthFlowError: When the user can't be read.
        """

        raise NotImplementedError()

    def create_oauth_session(self, instance) -> OAuth2Session:
        session = OAuth2Session(
            self.get_client_id(instance),
            redirect_uri=self.get_callback_url(instance),
            scope=self.scope,
        )
        if self.guards_configurable_urls:
            enforce_sso_ssrf_protection(session)
        return session

    def get_authorization_url(
        self,
        instance,
        session,
        request_data: Optional[Dict[str, Any]] = None,
    ) -> str:
        """
        :param instance: The provider the user wants to log in with.
        :param session: The Django session of the request, to keep the state in.
        :param request_data: The data of the login request to remember.
        :return: The URL of the provider the browser must be sent to.
        """

        oauth_session = self.create_oauth_session(instance)
        url, state = oauth_session.authorization_url(
            self.get_authorization_endpoint(instance)
        )
        store_oauth_state(session, instance, state, request_data)
        return url

    def get_user_info(
        self, instance, code: str, request_data: Optional[Dict[str, Any]] = None
    ) -> UserInfo:
        """
        Exchanges the authorization code and reads the user.

        :param instance: The provider the browser returned from.
        :param code: The authorization code of the callback.
        :param request_data: The data of the login request, with the language and the
            workspace invitation.
        :raises AuthFlowError: When anything in the flow fails.
        :return: The information about the user.
        """

        request_data = request_data or {}
        try:
            oauth_session = self.create_oauth_session(instance)
            token = oauth_session.fetch_token(
                self.get_token_endpoint(instance),
                code=code,
                client_secret=self.get_client_secret(instance),
                timeout=SSO_REQUEST_TIMEOUT_SECONDS,
            )
            user_info = self.parse_user_info(instance, oauth_session, token)
        except AuthFlowError:
            raise
        except Exception as exc:
            logger.warning("OAuth2 flow failed: {!r}", exc)
            raise AuthFlowError() from exc

        user_info.language = request_data.get("language")
        user_info.workspace_invitation_token = request_data.get(
            "workspace_invitation_token"
        )
        user_info.workspace_invitation_link_slug = request_data.get(
            "workspace_invitation_link_slug"
        )
        return user_info

    @staticmethod
    def get_json(oauth_session: OAuth2Session, url: str, **kwargs) -> Any:
        response = oauth_session.get(url, timeout=SSO_REQUEST_TIMEOUT_SECONDS, **kwargs)
        response.raise_for_status()
        return response.json()

    @staticmethod
    def build_user_info(email: Optional[str], name: Optional[str], verified=True):
        if not email:
            raise AuthFlowError()
        return UserInfo(email, (name or "").strip() or email, email_verified=verified)


def get_oauth_backend_url() -> str:
    return str(settings.OAUTH_BACKEND_URL).rstrip("/")


def instance_callback_url(provider_id: int) -> str:
    return f"{get_oauth_backend_url()}/api/sso/oauth2/callback/{provider_id}/"


def instance_login_url(provider_id: int) -> str:
    return f"{get_oauth_backend_url()}/api/sso/oauth2/login/{provider_id}/"


# --- Provider specific parsing ---------------------------------------------------


def parse_google_user_info(oauth_session: OAuth2Session) -> UserInfo:
    data = OAuth2FlowMixin.get_json(
        oauth_session, "https://www.googleapis.com/oauth2/v1/userinfo"
    )
    return OAuth2FlowMixin.build_user_info(
        data.get("email"), data.get("name"), bool(data.get("verified_email", True))
    )


def parse_github_user_info(oauth_session: OAuth2Session, access_token: str) -> UserInfo:
    data = OAuth2FlowMixin.get_json(oauth_session, "https://api.github.com/user")
    # The OAuth2 session would replace the header with a bearer token, while the
    # `token` scheme is the documented one for this endpoint.
    response = requests.get(
        "https://api.github.com/user/emails",
        headers={"Authorization": f"token {access_token}"},
        timeout=SSO_REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    emails = response.json()
    if not isinstance(emails, list) or not emails:
        raise AuthFlowError()
    chosen = next((e for e in emails if e.get("primary")), emails[0])
    return OAuth2FlowMixin.build_user_info(
        chosen.get("email"), data.get("name"), bool(chosen.get("verified", False))
    )


def parse_gitlab_user_info(oauth_session: OAuth2Session, base_url: str) -> UserInfo:
    data = OAuth2FlowMixin.get_json(
        oauth_session, f"{base_url.rstrip('/')}/api/v4/user"
    )
    verified = True
    if "confirmed_at" in data:
        verified = data["confirmed_at"] is not None
    return OAuth2FlowMixin.build_user_info(
        data.get("email"), data.get("name"), verified
    )


def parse_facebook_user_info(oauth_session: OAuth2Session) -> UserInfo:
    data = OAuth2FlowMixin.get_json(
        oauth_session, "https://graph.facebook.com/me?fields=id,email,name"
    )
    return OAuth2FlowMixin.build_user_info(data.get("email"), data.get("name"))


def apply_facebook_fix(oauth_session: OAuth2Session) -> OAuth2Session:
    return facebook_compliance_fix(oauth_session)


# --- OpenID Connect ----------------------------------------------------------------


def discover_openid_configuration(base_url: str) -> Dict[str, str]:
    """
    Reads the endpoints of an OpenID Connect provider from its discovery document.

    :param base_url: The base URL of the provider.
    :raises InvalidProviderUrl: When the document can't be fetched or is incomplete.
    :return: The values to store on the provider.
    """

    url = f"{base_url.rstrip('/')}/.well-known/openid-configuration"
    try:
        response = get_sso_request_function()(
            "get", url, timeout=SSO_REQUEST_TIMEOUT_SECONDS
        )
        response.raise_for_status()
        data = response.json()
        return {
            "authorization_url": data["authorization_endpoint"],
            "access_token_url": data["token_endpoint"],
            "user_info_url": data.get("userinfo_endpoint", ""),
            "jwks_url": data.get("jwks_uri", ""),
            "issuer": data.get("issuer", ""),
        }
    except Exception as exc:
        logger.info("OpenID Connect discovery of {} failed: {!r}", url, exc)
        raise InvalidProviderUrl() from exc


def _fetch_jwks(jwks_url: str) -> Dict[str, Any]:
    response = get_sso_request_function()(
        "get", jwks_url, timeout=SSO_REQUEST_TIMEOUT_SECONDS
    )
    response.raise_for_status()
    return response.json()


def get_signing_key(jwks_url: str, kid: Optional[str]):
    """
    Finds the key an id token was signed with. The keys are cached for an hour and
    refetched once when the key isn't known, as the provider may have rotated them.

    :raises AuthFlowError: When the keys can't be fetched or don't have the key.
    """

    cache_key = f"sso_oidc_jwks_{jwks_url}"

    def find(jwks):
        for jwk in jwks.get("keys", []):
            if kid is None or jwk.get("kid") == kid:
                return jwt.PyJWK.from_dict(jwk).key
        return None

    try:
        jwks = global_cache.get(
            cache_key,
            default=lambda: _fetch_jwks(jwks_url),
            timeout=JWKS_CACHE_SECONDS,
        )
        key = find(jwks)
        if key is None:
            global_cache.invalidate(invalidate_key=cache_key)
            jwks = global_cache.get(
                cache_key,
                default=lambda: _fetch_jwks(jwks_url),
                timeout=JWKS_CACHE_SECONDS,
            )
            key = find(jwks)
    except Exception as exc:
        logger.warning("Could not fetch the signing keys {}: {!r}", jwks_url, exc)
        raise AuthFlowError() from exc

    if key is None:
        raise AuthFlowError()
    return key


def parse_bool_claim(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return bool(value)


class OpenIdConnectFlowMixin(OAuth2FlowMixin):
    """
    The OpenID Connect behavior for the models that use `OIDCMixin`.
    """

    scope = "openid email profile"
    guards_configurable_urls = True

    def get_authorization_endpoint(self, instance) -> str:
        return instance.authorization_url

    def get_token_endpoint(self, instance) -> str:
        return instance.access_token_url

    def get_claims(
        self, instance, oauth_session: OAuth2Session, token: Dict[str, Any]
    ) -> Dict[str, Any]:
        if instance.use_id_token:
            id_token = token.get("id_token")
            if not id_token:
                raise AuthFlowError()
            try:
                header = jwt.get_unverified_header(id_token)
                key = get_signing_key(instance.jwks_url, header.get("kid"))
                return jwt.decode(
                    id_token,
                    key,
                    algorithms=["RS256"],
                    audience=instance.client_id,
                    issuer=instance.issuer or None,
                    options={"verify_iss": bool(instance.issuer)},
                )
            except AuthFlowError:
                raise
            except Exception as exc:
                logger.warning("Invalid OpenID Connect id token: {!r}", exc)
                raise AuthFlowError() from exc
        return self.get_json(oauth_session, instance.user_info_url)

    def parse_user_info(
        self, instance, oauth_session: OAuth2Session, token: Dict[str, Any]
    ) -> UserInfo:
        claims = self.get_claims(instance, oauth_session, token)

        email = claims.get(instance.email_attr_key) if instance.email_attr_key else None
        if not email or not isinstance(email, str):
            raise AuthFlowError()

        first_name = claims.get(instance.first_name_attr_key) or ""
        last_name = (
            claims.get(instance.last_name_attr_key) or ""
            if instance.last_name_attr_key
            else ""
        )
        name = f"{first_name} {last_name}".strip() or email

        # The email is only trusted when the provider says that it checked the very
        # address used as login: the standard `email` claim, flagged by `email_verified`.
        email_claim = claims.get("email")
        verified = (
            isinstance(email_claim, str)
            and normalize_email_address(email_claim) == normalize_email_address(email)
            and "email_verified" in claims
            and parse_bool_claim(claims["email_verified"])
        )

        return UserInfo(email, name, email_verified=verified)
