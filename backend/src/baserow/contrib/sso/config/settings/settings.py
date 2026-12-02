import os

from baserow.config.settings.utils import str_to_bool


def setup(settings):
    """
    Adds the settings of the single sign on module. Applying them from the module
    keeps the shared base settings untouched.
    """

    # Whether an existing user can log in via an SSO provider they didn't originally
    # sign up with.
    settings.BASEROW_ALLOW_MULTIPLE_SSO_PROVIDERS_FOR_SAME_ACCOUNT = str_to_bool(
        os.getenv("BASEROW_ALLOW_MULTIPLE_SSO_PROVIDERS_FOR_SAME_ACCOUNT", "false")
    )

    # When `False`, the requests to URLs an admin configures (OIDC discovery, JWKS,
    # token and user info endpoints) can't reach private or internal addresses.
    settings.BASEROW_SSO_ALLOW_PRIVATE_ADDRESS = str_to_bool(
        os.getenv("BASEROW_SSO_ALLOW_PRIVATE_ADDRESS", "true")
    )
