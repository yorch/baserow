"""
Helpers to test the SAML flows with a real, signed response. A throw away identity
provider key pair is generated, so nothing secret is kept in the repository.
"""

import base64
import datetime
import functools
import tempfile
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

IDP_ENTITY_ID = "https://idp.example.com/metadata"
IDP_SSO_URL = "https://idp.example.com/sso"
SECOND_IDP_ENTITY_ID = "https://other-idp.example.com/metadata"

METADATA_TEMPLATE = """<?xml version="1.0"?>
<md:EntityDescriptor xmlns:md="urn:oasis:names:tc:SAML:2.0:metadata" entityID="{entity_id}">
  <md:IDPSSODescriptor WantAuthnRequestsSigned="false" protocolSupportEnumeration="urn:oasis:names:tc:SAML:2.0:protocol">
    <md:KeyDescriptor use="signing">
      <ds:KeyInfo xmlns:ds="http://www.w3.org/2000/09/xmldsig#">
        <ds:X509Data>
          <ds:X509Certificate>{certificate}</ds:X509Certificate>
        </ds:X509Data>
      </ds:KeyInfo>
    </md:KeyDescriptor>
    <md:NameIDFormat>urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress</md:NameIDFormat>
    <md:SingleSignOnService Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect" Location="{sso_url}"/>
    <md:SingleSignOnService Binding="urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST" Location="{sso_url}"/>
  </md:IDPSSODescriptor>
</md:EntityDescriptor>
"""


class FakeIdentityProvider:
    """
    A minimal SAML identity provider that can sign responses with its own key pair.
    """

    def __init__(self, entity_id: str = IDP_ENTITY_ID, sso_url: str = IDP_SSO_URL):
        self.entity_id = entity_id
        self.sso_url = sso_url
        self.directory = Path(tempfile.mkdtemp(prefix="baserow-saml-"))
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "idp.example.com")])
        now = datetime.datetime.now(datetime.timezone.utc)
        certificate = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=30))
            .sign(key, hashes.SHA256())
        )
        self.key_file = self.directory / "idp.key"
        self.cert_file = self.directory / "idp.pem"
        self.key_file.write_bytes(
            key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.TraditionalOpenSSL,
                serialization.NoEncryption(),
            )
        )
        pem = certificate.public_bytes(serialization.Encoding.PEM)
        self.cert_file.write_bytes(pem)
        self.certificate = "".join(pem.decode().splitlines()[1:-1])

    @property
    def metadata(self) -> str:
        return METADATA_TEMPLATE.format(
            entity_id=self.entity_id,
            certificate=self.certificate,
            sso_url=self.sso_url,
        )

    def create_response(self, acs_url: str, attributes: dict, name_id: str) -> str:
        """
        :return: A base64 encoded signed SAML response, issued for the service
            provider that has the ACS URL as entity id.
        """

        from saml2 import BINDING_HTTP_POST, BINDING_HTTP_REDIRECT
        from saml2.config import IdPConfig
        from saml2.metadata import entity_descriptor
        from saml2.config import SPConfig
        from saml2.server import Server
        from saml2.sigver import get_xmlsec_binary

        sp_config = SPConfig()
        sp_config.load(
            {
                "entityid": acs_url,
                "service": {
                    "sp": {
                        "endpoints": {
                            "assertion_consumer_service": [
                                (acs_url, BINDING_HTTP_POST),
                            ]
                        }
                    }
                },
            }
        )
        sp_metadata = str(entity_descriptor(sp_config))

        config = IdPConfig()
        config.load(
            {
                "entityid": self.entity_id,
                "xmlsec_binary": get_xmlsec_binary(),
                "key_file": str(self.key_file),
                "cert_file": str(self.cert_file),
                "service": {
                    "idp": {
                        "endpoints": {
                            "single_sign_on_service": [
                                (self.sso_url, BINDING_HTTP_REDIRECT),
                                (self.sso_url, BINDING_HTTP_POST),
                            ]
                        },
                        "policy": {"default": {"lifetime": {"minutes": 15}}},
                    }
                },
                "metadata": {"inline": [sp_metadata]},
            }
        )
        server = Server(config=config)
        response = server.create_authn_response(
            {key: [value] for key, value in attributes.items()},
            in_response_to="id-unsolicited",
            destination=acs_url,
            sp_entity_id=acs_url,
            name_id=None,
            userid=name_id,
            sign_response=True,
            sign_assertion=False,
            authn={
                "class_ref": "urn:oasis:names:tc:SAML:2.0:ac:classes:Password",
                "authn_auth": "https://idp.example.com/login",
            },
        )
        return base64.b64encode(str(response).encode()).decode()


@functools.lru_cache(maxsize=1)
def get_identity_provider() -> FakeIdentityProvider:
    return FakeIdentityProvider()


@functools.lru_cache(maxsize=1)
def get_second_identity_provider() -> FakeIdentityProvider:
    return FakeIdentityProvider(entity_id=SECOND_IDP_ENTITY_ID)
