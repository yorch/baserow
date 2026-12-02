import base64
import functools
import os
import time
from typing import Any, Dict, List, Optional, Type
from xml.etree.ElementTree import Element

from django.core.cache import cache
from django.db.models import QuerySet

import defusedxml.ElementTree as safe_et
import saml2
import xmlschema
from loguru import logger
from saml2 import BINDING_HTTP_POST, BINDING_HTTP_REDIRECT
from saml2.client import Saml2Client
from saml2.config import Config as Saml2Config
from saml2.sigver import get_xmlsec_binary
from saml2.time_util import str_to_time

from baserow.contrib.sso.exceptions import (
    InvalidSamlConfiguration,
    InvalidSamlRequest,
    InvalidSamlResponse,
)
from baserow.core.auth_provider.types import UserInfo

SAML_ASSERTION_NS = "{urn:oasis:names:tc:SAML:2.0:assertion}"
SAML_PROTOCOL_NS = "{urn:oasis:names:tc:SAML:2.0:protocol}"
SAML_METADATA_NS = "{urn:oasis:names:tc:SAML:2.0:metadata}"

# The attribute the identity providers that don't map the first and last name
# separately give the full name in.
LEGACY_NAME_ATTRIBUTE = "user.name"

# How long the id of an accepted assertion is remembered when the assertion doesn't
# say when it expires, and the bounds applied to the time it does say.
ASSERTION_MEMORY_DEFAULT_SECONDS = 3600
ASSERTION_MEMORY_MIN_SECONDS = 300
ASSERTION_MEMORY_MAX_SECONDS = 24 * 3600


@functools.lru_cache(maxsize=1)
def _get_metadata_schema() -> xmlschema.XMLSchema:
    path = os.path.join(
        os.path.dirname(saml2.__file__),
        "data",
        "schemas",
        "saml-schema-metadata-2.0.xsd",
    )
    return xmlschema.XMLSchema(path)


def is_valid_metadata(metadata: str) -> bool:
    """
    :param metadata: The XML metadata of an identity provider.
    :return: Whether the metadata is valid according to the SAML metadata schema and
        describes at least one entity.
    """

    try:
        # Parsing with defusedxml first refuses entity expansion and external
        # references before the schema validator sees the document.
        safe_et.fromstring(metadata)
        return bool(_get_metadata_schema().is_valid(metadata)) and bool(
            SamlAuthProviderHandler.get_entity_ids(metadata)
        )
    except Exception:
        return False


class SamlAuthProviderHandler:
    """
    Serves the SAML flows for the providers of `model_class`. The handler of the
    providers of an application reuses it with its own model.
    """

    # Resolved lazily to avoid importing the models at import time.
    model_class: Optional[Type] = None

    @classmethod
    def get_model_class(cls):
        if cls.model_class is None:
            from baserow.contrib.sso.models import SamlAuthProviderModel

            return SamlAuthProviderModel
        return cls.model_class

    @classmethod
    def get_entity_ids(cls, metadata: str) -> List[str]:
        """
        :param metadata: The XML metadata of an identity provider.
        :return: The entity ids the metadata describes.
        """

        try:
            root = safe_et.fromstring(metadata)
        except Exception:
            return []
        entity_ids = []
        for element in root.iter(f"{SAML_METADATA_NS}EntityDescriptor"):
            entity_id = element.attrib.get("entityID")
            if entity_id:
                entity_ids.append(entity_id)
        return entity_ids

    @classmethod
    def list_enabled_providers(cls, base_queryset: Optional[QuerySet] = None):
        queryset = (
            base_queryset
            if base_queryset is not None
            else cls.get_model_class().objects.all()
        )
        return queryset.filter(enabled=True)

    @classmethod
    def get_provider_for_email(
        cls, email: Optional[str], base_queryset: Optional[QuerySet] = None
    ):
        """
        Finds the enabled provider a login request is for.

        :param email: The email address of the user. Its domain selects the provider.
            Without an email the only enabled provider is used.
        :param base_queryset: The providers that can be used.
        :raises InvalidSamlRequest: When there isn't exactly one matching provider.
        :return: The provider.
        """

        queryset = cls.list_enabled_providers(base_queryset)
        if email:
            domain = email.rsplit("@", 1)[-1].lower() if "@" in email else ""
            candidates = [p for p in queryset if (p.domain or "").lower() == domain]
        else:
            candidates = list(queryset[:2])
        if len(candidates) != 1:
            raise InvalidSamlRequest()
        return candidates[0]

    @classmethod
    def get_saml_client(cls, provider, acs_url: str) -> Saml2Client:
        """
        :param provider: The provider to talk to.
        :param acs_url: The absolute URL our assertion consumer service listens on.
        :return: A client configured as service provider for the given identity
            provider.
        """

        try:
            xmlsec_binary = get_xmlsec_binary()
        except Exception:
            xmlsec_binary = None
        settings = {
            "entityid": acs_url,
            "allow_unknown_attributes": True,
            "service": {
                "sp": {
                    "endpoints": {
                        "assertion_consumer_service": [
                            (acs_url, BINDING_HTTP_REDIRECT),
                            (acs_url, BINDING_HTTP_POST),
                        ],
                    },
                    "allow_unsolicited": True,
                    "authn_requests_signed": False,
                    "logout_requests_signed": True,
                    "want_assertions_signed": False,
                    "want_response_signed": False,
                    "want_assertions_or_response_signed": True,
                }
            },
            "metadata": {"inline": [provider.metadata]},
        }
        if xmlsec_binary:
            settings["xmlsec_binary"] = xmlsec_binary
        config = Saml2Config()
        config.load(settings)
        return Saml2Client(config=config)

    @classmethod
    def get_sign_in_url(cls, provider, acs_url: str, relay_state: str) -> str:
        """
        :param provider: The provider the user must authenticate with.
        :param acs_url: The URL the identity provider answers to.
        :param relay_state: The state the identity provider hands back unchanged.
        :raises InvalidSamlRequest: When the request can't be prepared.
        :return: The URL of the identity provider the browser must be sent to.
        """

        try:
            client = cls.get_saml_client(provider, acs_url)
            entity_ids = cls.get_entity_ids(provider.metadata)
            _, info = client.prepare_for_authenticate(
                entityid=entity_ids[0] if entity_ids else None,
                relay_state=relay_state,
                binding=BINDING_HTTP_REDIRECT,
            )
            return dict(info["headers"])["Location"]
        except Exception as exc:
            logger.warning("Could not prepare the SAML request: {!r}", exc)
            raise InvalidSamlRequest() from exc

    @classmethod
    def _decode_response(cls, saml_response: str) -> bytes:
        try:
            return base64.b64decode(saml_response, validate=False)
        except Exception as exc:
            raise InvalidSamlResponse() from exc

    @classmethod
    def get_response_issuer(cls, saml_response: str) -> str:
        """
        :param saml_response: The base64 encoded response of the identity provider.
        :raises InvalidSamlResponse: When the response can't be read.
        :return: The issuer of the response.
        """

        try:
            root: Element = safe_et.fromstring(cls._decode_response(saml_response))
            issuer = root.find(f"{SAML_ASSERTION_NS}Issuer")
            if issuer is None:
                issuer = root.find(
                    f"{SAML_ASSERTION_NS}Assertion/{SAML_ASSERTION_NS}Issuer"
                )
            if issuer is None or not (issuer.text or "").strip():
                raise InvalidSamlResponse()
            return issuer.text.strip()
        except InvalidSamlResponse:
            raise
        except Exception as exc:
            raise InvalidSamlResponse() from exc

    @classmethod
    def get_provider_from_saml_response(
        cls, saml_response: str, base_queryset: Optional[QuerySet] = None
    ):
        """
        Finds the enabled provider that issued the response. The issuer must be equal
        to the entity id in the metadata of the provider.

        :param saml_response: The base64 encoded response of the identity provider.
        :param base_queryset: The providers that can be used.
        :raises InvalidSamlResponse: When the response can't be read.
        :raises InvalidSamlConfiguration: When no enabled provider issued it.
        :return: The provider.
        """

        issuer = cls.get_response_issuer(saml_response)
        for provider in cls.list_enabled_providers(base_queryset):
            if issuer in cls.get_entity_ids(provider.metadata):
                return provider
        raise InvalidSamlConfiguration()

    @classmethod
    def _remember_assertion(cls, provider, authn_response) -> None:
        """
        Accepts every assertion once. The id of an accepted assertion is kept until
        it would have expired anyway, so a captured response can't be posted again.

        :raises InvalidSamlResponse: When the assertion has no id or was seen before.
        """

        assertion = getattr(authn_response, "assertion", None)
        assertion_id = getattr(assertion, "id", None) or getattr(
            getattr(authn_response, "response", None), "id", None
        )
        if not assertion_id:
            raise InvalidSamlResponse()

        timeout = ASSERTION_MEMORY_DEFAULT_SECONDS
        try:
            not_on_or_after = assertion.conditions.not_on_or_after
            timeout = int(str_to_time(not_on_or_after) - time.time())
        except Exception:  # noqa: BLE001
            pass
        timeout = min(
            max(timeout, ASSERTION_MEMORY_MIN_SECONDS), ASSERTION_MEMORY_MAX_SECONDS
        )

        key = (
            f"sso-saml-assertion-{type(provider).__name__}-{provider.id}-{assertion_id}"
        )
        # `add` only stores the key when it is missing, atomically.
        if not cache.add(key, 1, timeout=timeout):
            logger.warning("A SAML assertion was presented more than once")
            raise InvalidSamlResponse()

    @classmethod
    def get_user_info_from_response(
        cls,
        provider,
        saml_response: str,
        acs_url: str,
        request_data: Optional[Dict[str, Any]] = None,
    ) -> UserInfo:
        """
        Validates the response and extracts the user the identity provider vouches for.

        :param provider: The provider that issued the response.
        :param saml_response: The base64 encoded response.
        :param acs_url: The URL the identity provider answered to.
        :param request_data: The data of the login request: language and invitation.
        :raises InvalidSamlResponse: When the response isn't valid.
        :return: The information about the user.
        """

        request_data = request_data or {}
        try:
            client = cls.get_saml_client(provider, acs_url)
            authn_response = client.parse_authn_request_response(
                saml_response, BINDING_HTTP_POST
            )
            if (
                authn_response is None
                or not authn_response.name_id
                or not authn_response.issuer()
            ):
                raise InvalidSamlResponse()
            identity = authn_response.get_identity()
            if not identity:
                raise InvalidSamlResponse()
        except InvalidSamlResponse:
            raise
        except Exception as exc:
            logger.warning("Invalid SAML response: {!r}", exc)
            raise InvalidSamlResponse() from exc

        def first_value(key: str) -> Optional[str]:
            values = identity.get(key) if key else None
            if not values:
                return None
            value = values[0] if isinstance(values, (list, tuple)) else values
            return str(value).strip() or None

        email = first_value(provider.email_attr_key)
        if not email:
            raise InvalidSamlResponse()

        # A provider that belongs to a domain only vouches for addresses of it.
        provider_domain = (getattr(provider, "domain", None) or "").strip().lower()
        if provider_domain:
            email_domain = (
                email.rsplit("@", 1)[-1].strip().lower() if "@" in email else ""
            )
            if email_domain != provider_domain:
                logger.warning("The SAML email is outside the domain of the provider")
                raise InvalidSamlResponse()

        cls._remember_assertion(provider, authn_response)

        first_name = first_value(provider.first_name_attr_key)
        last_name = first_value(provider.last_name_attr_key)
        name = " ".join(part for part in (first_name, last_name) if part).strip()
        if not name:
            name = first_value(LEGACY_NAME_ATTRIBUTE) or email

        return UserInfo(
            email,
            name,
            language=request_data.get("language"),
            workspace_invitation_token=request_data.get("workspace_invitation_token"),
            workspace_invitation_link_slug=request_data.get(
                "workspace_invitation_link_slug"
            ),
            # The administrator is responsible for requiring verified emails at the
            # identity provider.
            email_verified=True,
        )

    @classmethod
    def mark_verified(cls, provider) -> None:
        """
        Remembers that a user has logged in with the provider.
        """

        if not provider.is_verified:
            provider.is_verified = True
            provider.save(update_fields=["is_verified"])
