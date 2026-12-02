class InvalidSamlConfiguration(Exception):
    """Raised when no SAML provider matches or the configuration is unusable."""


class InvalidSamlRequest(Exception):
    """Raised when a SAML login request can't be served."""


class InvalidSamlResponse(Exception):
    """Raised when the SAML response of the identity provider isn't valid."""


class SamlProviderForDomainAlreadyExists(Exception):
    """Raised when two SAML providers would share the same email domain."""


class InvalidProviderUrl(Exception):
    """Raised when the URL doesn't point to a provider of the expected type."""


class AuthFlowError(Exception):
    """Raised when the OAuth2/OIDC authentication flow can't be completed."""
