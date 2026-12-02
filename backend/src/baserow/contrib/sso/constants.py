from enum import Enum

# The session keys the OAuth2 flows keep their state in.
OAUTH_STATE_SESSION_KEY = "oauth_state"
OAUTH_STATE_PROVIDER_SESSION_KEY = "oauth_state_provider"
OAUTH_REQUEST_DATA_SESSION_KEY = "oauth_request_data"
OAUTH_PROVIDER_ID_SESSION_KEY = "oauth_2_provider_id"

# The signed session cookie can't hold more than ~4kB.
OAUTH_SESSION_MAX_BYTES = 3900

SAML_LOGIN_PATH = "/login/saml"
LOGIN_ERROR_PATH = "/login/error"
DEFAULT_REDIRECT_PATH = "/all-workspaces"


class SsoErrorCode(str, Enum):
    INVALID_SAML_REQUEST = "errorInvalidSamlRequest"
    INVALID_SAML_RESPONSE = "errorInvalidSamlResponse"
    USER_DEACTIVATED = "errorUserDeactivated"
    PROVIDER_DOES_NOT_EXIST = "errorProviderDoesNotExist"
    AUTH_FLOW_ERROR = "errorAuthFlowError"
    DIFFERENT_PROVIDER = "errorDifferentProvider"
    UNVERIFIED_EMAIL = "errorUnverifiedEmail"
    WORKSPACE_INVITATION_EMAIL_MISMATCH = "errorWorkspaceInvitationEmailMismatch"
    INVITATION_LINK_INVALID = "errorInvitationLinkInvalid"
    SIGNUP_DISABLED = "errorSignupDisabled"
