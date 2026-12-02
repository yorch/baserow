# Spec: Enterprise SSO + Application Users (user sources / app auth providers)

Clean-room behavioural spec. All features are always enabled: the original gated on the `SSO`
feature (instance login SSO), `BUILDER_SSO` ("application_user_sso", app SSO providers) and a
license-derived "application user limit"; in the rebuild NOTHING is gated and there is no limit.
Wherever the original called `check_sso_feature_is_active_or_raise` / `is_sso_feature_active`,
just proceed. The "application user limit" machinery (usage notifications, grace period, hourly
task, `ApplicationUserLimitReached`, `APPLICATION_USER_LIMIT_REACHED` SSO error code,
`BASEROW_APPLICATION_USER_*` settings) is licensing: DO NOT implement it (drop the error-code
branch / keep the enum value harmlessly only if the frontend locale needs it; recommended: drop).

Package layout to mirror (enterprise backend, `baserow_enterprise`): `sso/`, `sso/saml/`,
`sso/oauth2/`, `integrations/local_baserow/` (user source + password provider types),
`integrations/common/sso/{saml,oauth2}/`, `api/sso/`, `api/admin/auth_provider/`,
`api/integrations/common/sso/`, `builder/tools/user_sources.py` + `login.py`,
`mcp/builder/user_sources/`. Frontend: `baserow_enterprise/authProviderTypes.js`,
`integrations/userSourceTypes.js`, `integrations/appAuthProviderTypes.js`, admin components.

---------------------------------------------------------------------------------------------
## 1. Summary & user stories

Instance-level SSO ("auth providers"):
- Instance admin (staff) configures one or more external identity providers so people can sign in
  to Baserow itself: SAML (one provider per email domain), generic OAuth2 presets Google, GitHub,
  Facebook, GitLab (self-hosted base URL), and OpenID Connect (auto-discovery by base URL).
- A visitor on the login page sees login options (buttons per OAuth2 provider, a "Login with SAML
  SSO" action) and is redirected to the IdP; on return a Baserow user is found or auto-created
  and logged in (refresh token + signed session passed to the frontend in the redirect URL).
- Admin can enable/disable providers (never the last enabled one), edit, delete; the password
  provider ("Email and password authentication") is a built-in always-present provider that can
  only be enabled/disabled.

Application users (Application Builder end-users, separate from Baserow users):
- Builder editor creates a **user source** on an application (type `local_baserow`): a Baserow
  table whose rows are users (email field, name field, optional role field), read via a Local
  Baserow integration.
- Editor attaches **app auth providers** to the user source: `local_baserow_password`
  (email+password checked against a Password field), `saml` (per-domain SAML), `openid_connect`.
  App users log into the published/preview app via an `auth_form` element; SSO providers
  auto-create the user row on first login.
- Roles come from the role field (or a default per-user-source role) and feed element visibility.
- Editors can list/search user source users, see a cached user count; AI/MCP tool can scaffold a
  user source + users table + login page.

Core already ships (MIT, in `backend/src/baserow/...`): the user source API/handler/service/
actions/trash/undo/operations/signals/JWT tokens, `UserSourceUser`, `AppAuthProvider` base model,
`AppAuthProviderHandler`, login/refresh/blacklist endpoints, admin-less `login-options` endpoint.
The rebuild only supplies the types, models, SSO flows, views, admin UI and builder UI pieces.

---------------------------------------------------------------------------------------------
## 2. Backend

### 2.0 Core extension points (read these in core)
- `baserow.core.auth_provider.registries.BaseAuthProviderType` (create/update/delete hooks:
  `before_create/create/after_create/before_update/update/after_update/before_delete/delete/
  after_delete`, `list_providers`, `can_create_new_providers`, `can_delete_existing_providers`,
  abstract `get_or_create_user_and_sign_in`) and `AuthenticationProviderTypeRegistry`
  (registry name `authentication_provider`, instance **`baserow.core.registries.auth_provider_type_registry`**;
  `get_login_options(**kwargs)` per type; `get_all_available_login_options()` aggregates;
  `api_urls` mounted by `baserow/api/urls.py`).
- `baserow.core.auth_provider.auth_provider_types.AuthProviderType` (base for instance-level
  types: implements `get_or_create_user_and_sign_in`, `get_user_and_sign_in`, `create_user`,
  `export_serialized`; `PasswordAuthProviderType`, `type="password"`). Models:
  `baserow.core.auth_provider.models.AuthProviderModel` (polymorphic: `domain` nullable CharField(255),
  `enabled` bool default True, `content_type`, M2M `users` -> auth.User, `get_next_provider_id()`,
  `user_signed_in`), `PasswordAuthProviderModel`. `baserow.core.auth_provider.handler.AuthProviderHandler`
  (`get_auth_provider_by_id`, `list_all_auth_providers`, `create_auth_provider`, `update_auth_provider`,
  `delete_auth_provider`), `PasswordProviderHandler.get()`. `UserInfo` dataclass
  (`email, name, language, workspace_invitation_token, workspace_invitation_link_slug, email_verified=True`)
  in `baserow.core.auth_provider.types`. Exceptions in `baserow.core.auth_provider.exceptions`
  (`AuthProviderModelNotFound, DifferentAuthProvider, CannotCreateAuthProvider, CannotDeleteAuthProvider,
  CannotDisableLastAuthProvider, UnverifiedEmailFromProvider`). `validate_domain` in `.validators`.
  Core API errors: `baserow.api.auth_provider.errors` (ERROR_AUTH_PROVIDER_DOES_NOT_EXIST 404,
  ERROR_AUTH_PROVIDER_CANNOT_BE_CREATED/_DELETED 400, ERROR_CANNOT_DISABLE_ALL_AUTH_PROVIDERS 400),
  `AuthProviderSerializer` (id,type,domain,enabled) and `GET /api/auth-provider/login-options/`.
- **app auth provider registry**: `baserow.core.app_auth_providers.registries.app_auth_provider_type_registry`
  (`AppAuthenticationProviderTypeRegistry`, name `app_auth_provider`, has `api_urls`, mounted in
  `baserow/api/user_sources/urls.py`); base type `baserow.core.app_auth_providers.auth_provider_types.AppAuthProviderType`
  (attrs: `compatible_user_source_types`, `callback_token_query_param_prefix`,
  `callback_error_query_param_prefix`, `sensitive_fields`, `public_serializer_field_names`,
  hooks `after_user_source_update`, `export_prepared_values`, `get_pytest_params`, `apply_patch_pytest`,
  `check_user_source_compatibility`, `get_or_create_user_and_sign_in` which rejects
  `email_verified=False` then calls the user source type's `get_or_create_user`). Model base
  `baserow.core.app_auth_providers.models.AppAuthProvider` (FK `user_source`, `domain`, `enabled`,
  polymorphic, ordering id). `AppAuthProviderHandler` (list_app_auth_providers_for_user_source,
  create_app_auth_provider, export/import). Exceptions `IncompatibleUserSourceType`.
- **user_source registry**: `baserow.core.user_sources.registries.user_source_type_registry`
  (name `user_source`); base `UserSourceType` (abstract: `gen_uid, list_users, get_roles,
  create_user, get_user, authenticate, update_user_count, get_user_count`; concrete helpers
  `after_create/after_update` (re-create auth_providers when `auth_providers` in values),
  `serialize_property/deserialize_property/import_serialized`, `get_default_user_role`
  (`"__user_source_<id>"`), `get_or_create_user`). Model `UserSource` (FK application, name, FK
  integration SET_NULL, order, uid unique), `UserSourceUser` (stateless; `get_refresh_token()`
  -> `UserSourceToken` with claims user_source_uid, username, email, user id, role). Operations
  in `baserow.core.user_sources.operations` (e.g. `application.user_source.login/authenticate/
  read/update/delete`, `application.create_user_source`, `application.list_user_sources`). Signals
  `user_source_created/updated/deleted/moved`. Actions `baserow.core.user_sources.actions`
  (`CreateUserSourceActionType` etc.), trash type, `UserSourceHandler.get_user_source_by_uid`.
  Core user-source REST API is already present: see table in 2.3.
- Integration base: `baserow.core.integrations` (`IntegrationConsumerMixin`, `IntegrationHandler.
  is_integration_usable`); Local Baserow integration type
  `baserow.contrib.integrations.local_baserow.integration_types.LocalBaserowIntegrationType`
  (`authorized_subject` used as acting user).
- Registry mixins: `baserow.core.registry` (`EasyImportExportMixin`, `PublicCustomFieldsInstanceMixin`,
  `CustomFieldsInstanceMixin`, `MapAPIExceptionsInstanceMixin`, `APIUrlsInstanceMixin`).
- `baserow.api.decorators` (`map_exceptions`, `validate_body`, `validate_query_parameters`,
  `validate_body_custom_fields`), `baserow.api.utils.validate_data(_custom_fields)`,
  `DiscriminatorCustomFieldsMappingSerializer`.
- Session/token helpers: `baserow.core.user.utils.generate_session_tokens_for_user(user,
  include_refresh_token=True)`, `sign_user_session(user_id, refresh_token)`,
  `normalize_email_address`; `baserow.core.user.actions` (`CreateUserActionType`,
  `SignInUserActionType`); `AcceptWorkspaceInvitationActionType`; `global_cache`.

### 2.1 Domain model (all in app `baserow_enterprise`; polymorphic via core mixins)

Instance-level providers (each is multi-table-inheritance child of `AuthProviderModel`):
| Model | Fields (beyond inherited domain/enabled/users) |
|---|---|
| `GoogleAuthProviderModel` | name CharField(255); client_id CharField(191); secret CharField(191) |
| `FacebookAuthProviderModel` | same as Google |
| `GitHubAuthProviderModel` | same as Google |
| `GitLabAuthProviderModel` | name; base_url URLField; client_id; secret |
| `OpenIdConnectAuthProviderModel` | OIDC mixin fields (below) |
| `SamlAuthProviderModel` | SAML mixin fields (below); Meta ordering `["domain"]` |

OIDC field mixin (abstract, shared with the app-level model): name(255), base_url URLField,
client_id(191), secret(191), authorization_url URLField, access_token_url URLField,
user_info_url URLField, jwks_url URLField (default "", db_default ""), issuer URLField (default ""),
use_id_token bool (default False), email_attr_key CharField(32) default "email",
first_name_attr_key CharField(32) default "name", last_name_attr_key CharField(32) default "",
blank allowed.

SAML field mixin (abstract, shared): metadata TextField(blank) = IdP metadata XML;
is_verified bool default False (set True only after one successful login through this IdP);
email_attr_key CharField(32) default "user.email"; first_name_attr_key default "user.first_name";
last_name_attr_key default "user.last_name" (blank allowed). All new columns need db_default.
Behaviour: on save (pre_save) of `SamlAuthProviderModel`, if metadata changed vs DB, reset
`is_verified=False`.

Application-level models:
- `LocalBaserowUserSource(UserSource)`: table FK(Table, null, SET_NULL), email_field /
  name_field / role_field FK(Field, null, SET_NULL, related_name "+").
- `LocalBaserowPasswordAppAuthProvider(AppAuthProvider)`: password_field FK(Field, null,
  SET_NULL); property `is_configured` = type.is_configured(self).
- `SamlAppAuthProviderModel(SamlMixin, AppAuthProvider)` (ordering id) and
  `OpenIdConnectAppAuthProviderModel(OIDCMixin, AppAuthProvider)`.
Migrations: new tables for each; ZDM: new columns on existing tables need db_default/null (all above do).

### 2.2 Types registered (in `BaserowEnterpriseConfig.ready`)
- `auth_provider_type_registry`: `saml`, `google`, `facebook`, `github`, `gitlab`,
  `openid_connect` (plus core `password`).
- `user_source_type_registry`: `local_baserow`.
- `app_auth_provider_type_registry`: `local_baserow_password`, `saml`, `openid_connect`.
- MCP tool `setup_user_source` (group builder-edit) and builder tool helpers (section 4).

### 2.3 REST API

All paths below are under the backend `/api/` prefix.

**Admin auth providers** (staff only, `IsAdminUser`; mounted at `admin/auth-provider/`):
| Method | Path | Body / response |
|---|---|---|
| GET | `/admin/auth-provider/` | -> `{"auth_provider_types":[<type.export_serialized()>...]}`; each = `{type, can_create_new:bool, can_delete_existing:bool, auth_providers:[serialized providers]}`; SAML additionally `relay_state_url` (frontend `<PUBLIC_WEB_FRONTEND_URL>/all-workspaces`) and `acs_url` |
| POST | `/admin/auth-provider/` | body `{type, domain?, enabled?, ...type fields}` validated per type via custom-fields serializers; 200 returns provider; errors ERROR_REQUEST_BODY_VALIDATION, ERROR_AUTH_PROVIDER_CANNOT_BE_CREATED, type-specific mapped errors |
| GET | `/admin/auth-provider/{id}/` | provider; 404 ERROR_AUTH_PROVIDER_DOES_NOT_EXIST |
| PATCH | `/admin/auth-provider/{id}/` | partial update (all fields optional); ERROR_CANNOT_DISABLE_ALL_AUTH_PROVIDERS if disabling the only enabled provider |
| DELETE | `/admin/auth-provider/{id}/` | 204; ERROR_AUTH_PROVIDER_CANNOT_BE_DELETED, ERROR_CANNOT_DISABLE_ALL_AUTH_PROVIDERS (deleting the last enabled one) |
| GET | `/admin/auth-provider/next-id/` | `{"next_provider_id": int}` (guess of next PK so the admin UI can show the OAuth2 callback URL before creation; hidden from schema) |
Serializer fields per type (create/update `allowed_fields` / returned `serializer_field_names`):
- google/facebook/github: `name, client_id, secret`; gitlab: `name, base_url, client_id, secret`.
- openid_connect: allowed `name, base_url, client_id, secret, authorization_url, access_token_url,
  user_info_url, use_id_token, email_attr_key, first_name_attr_key, last_name_attr_key, issuer,
  jwks_url`; returned: `name, base_url, client_id, secret, use_id_token, email_attr_key,
  first_name_attr_key, last_name_attr_key`. On create/update with a `base_url`, the backend fetches
  `<base_url>/.well-known/openid-configuration` (timeout 120s) and fills authorization_url (authorization_endpoint),
  access_token_url (token_endpoint), user_info_url (userinfo_endpoint), jwks_url (jwks_uri), issuer;
  any failure -> `InvalidProviderUrl` -> 400 `ERROR_INVALID_PROVIDER_URL` ("The specified URL doesn't
  point to a valid provider of the provider type.").
- saml: allowed/returned `metadata` (required, CharField, validated against SAML metadata XSD ->
  "The metadata is not valid according to the XML schema."), `is_verified` (read-only),
  `email_attr_key, first_name_attr_key, last_name_attr_key (allow blank)`, plus `domain` (required,
  `validate_domain`). Domain must be unique among SAML providers on create/update ->
  400 `ERROR_SAML_PROVIDER_FOR_DOMAIN_ALREADY_EXISTS` ("You cannot have two SAML providers with the same domain, please choose a unique domain for each SAML provider.").
- `can_create_new_providers`/`can_delete_existing_providers` default true (password: false/false).
The core default `AuthProviderType.before_update/before_delete` enforce "never disable/delete
the last enabled provider" (any provider type counts, including password).

**Public login discovery**: `GET /api/auth-provider/login-options/` (core). Enterprise
`get_login_options` payloads (keyed by type; omitted when no enabled provider of that type):
- OAuth2 types (google, facebook, github, gitlab, openid_connect): `{type, items:[{redirect_url,
  name, type}], default_redirect_url}`; redirect_url = `<OAUTH_BACKEND_URL>/api/sso/oauth2/login/<provider_id>/`;
  default_redirect_url set only when exactly one item.
- saml: `{type:"saml", domain_required: bool(>1 enabled SAML providers), default_redirect_url}`;
  with exactly one enabled SAML provider default_redirect_url = absolute `…/api/sso/saml/login/`
  (frontend can redirect straight to IdP, no email asked); with >1 it is the frontend page
  `<PUBLIC_WEB_FRONTEND_URL>/login/saml`.
- password (core): `{type:"password"}` when password provider enabled.

**Instance SSO flow endpoints** (public, `AllowAny`, auth=[]; all redirect, never JSON on success):
| Method | Path | Behaviour |
|---|---|---|
| GET | `/sso/saml/login/` | query: `email?`, `original?`, `workspace_invitation_token?`, `workspace_invitation_link_slug?`, `language?`. Picks the enabled SAML provider whose `domain` equals the email's domain (if email given), else the only enabled one (zero or >1 matches -> InvalidSamlRequest). Builds a validated RelayState = frontend URL (see "URL validation") with remaining params as query, and 302-redirects to the IdP sign-in URL (SP-initiated AuthnRequest, HTTP-Redirect binding). Errors redirect to `/login/error?error=<SsoErrorCode>` |
| POST | `/sso/saml/acs/` | form body `SAMLResponse` (base64) and `RelayState` (URL). Finds provider by IdP issuer (enabled provider whose stored metadata contains the response Issuer), validates the SAML response with pysaml2, extracts attributes, finds/creates the Baserow user, marks provider `is_verified=True` if not yet, then 302 to the validated relay state with `?token=<refresh_token>&user_session=<signed session>`. RelayState query params (language, workspace_invitation_token, workspace_invitation_link_slug) are parsed back as request data; invalid ones -> INVALID_SAML_RESPONSE. Runs in a transaction. |
| GET | `/sso/saml/login-url/` | same query as login. Returns 200 `{"redirect_url": "<abs backend>/api/sso/saml/login/?<query>"}` after verifying a SAML provider exists for the email (400 `ERROR_SAML_INVALID_LOGIN_REQUEST` "No identity provider found with the given information." otherwise). Used by the frontend SAML login page. |
| GET | `/sso/oauth2/login/{provider_id}/` | query as above (`original` restricted: only relative URLs accepted; absolute ones are dropped). Stores random OAuth `state` + provider marker + request data in the Django session, 302 to provider authorization URL. Unknown provider -> redirect to error page PROVIDER_DOES_NOT_EXIST |
| GET | `/sso/oauth2/callback/{provider_id}/` | query `code`, `state`. Verifies state (constant-time compare; must match session, must be issued for the same provider; on success it is consumed, on failure left in session) else AUTH_FLOW_ERROR; exchanges code for token, fetches user info, get-or-create user, 302 to validated original URL with `token` + `user_session`. |
The OAuth2 URL group is registered only once even though 5 provider types each declare it (guard).
Errors from the user-facing flows are never raw JSON: they redirect to frontend
`<PUBLIC_WEB_FRONTEND_URL>/login/error?error=<code>` where code is one of the `SsoErrorCode` values:
`errorSsoFeatureNotActive` (drop in rebuild), `errorInvalidSamlRequest`, `errorInvalidSamlResponse`,
`errorUserDeactivated`, `errorProviderDoesNotExist`, `errorAuthFlowError`, `errorDifferentProvider`,
`errorUnverifiedEmail`, `errorWorkspaceInvitationEmailMismatch`, `errorInvitationLinkInvalid`,
`errorSignupDisabled`. Exception->code mapping: InvalidSamlConfiguration/InvalidSamlResponse/
RequestBodyValidationException(ACS)->INVALID_SAML_RESPONSE; InvalidSamlRequest/Configuration(login)
->INVALID_SAML_REQUEST; DeactivatedUserException->USER_DEACTIVATED; DifferentAuthProvider->
DIFFERENT_PROVIDER; UnverifiedEmailFromProvider->UNVERIFIED_EMAIL; WorkspaceInvitationEmailMismatch;
WorkspaceInvitationLinkDoesNotExist->INVITATION_LINK_INVALID; DisabledSignupError->SIGNUP_DISABLED;
AuthProviderModelNotFound->PROVIDER_DOES_NOT_EXIST; AuthFlowError->AUTH_FLOW_ERROR. Provide a
reusable `map_sso_exceptions` context-manager/decorator (mapping + optional custom `on_error`).

**Application SSO flow endpoints** (public; part of the `user_sources` URL namespace, produced by
the app auth provider types' `get_api_urls()`, URL names `api:user_sources:sso_saml:{login,acs}` and
`api:user_sources:sso_oauth2_openid_connect:{login,callback}`):
| Method | Path | Behaviour |
|---|---|---|
| GET | `/user-source/{user_source_uid}/sso/saml/login/` | query `email?`, `original?` (+ any other params kept in relay state). Resolves user source by uid (404 ERROR_USER_SOURCE_DOES_NOT_EXIST), SAML provider among that user source's enabled SAML providers (match by email domain, or the only one), RelayState = validated URL restricted to the application's own frontend URLs, redirect to IdP. Errors redirect back to the app page with query param `saml_error__<user_source_id>=<SsoErrorCode>` |
| POST | `/user-source/sso/saml/acs/` | form `SAMLResponse`, `RelayState`. Application is resolved from the RelayState URL (`CoreHandler.get_application_for_url`); provider from response issuer among that application's SAML app providers; signs in/creates the user via user source; 302 back to RelayState (restricted path rules, see below) with query `user_source_saml_token__<user_source_id>=<user refresh token>`. Failure with known app + user source: redirect with `saml_error__<id>=<code>`; failure without them: API error 400 ERROR_SAML_INVALID_LOGIN_REQUEST (or 404 application/user source errors) |
| GET | `/user-source/{user_source_uid}/sso/oauth2/openid_connect/login/` | query `iss` (required; the provider `base_url`), `original?`, `language?` etc. Finds the user source's OIDC provider with that base_url, stores provider id in session (`oauth_2_provider_id`), state, request data, redirects to the authorization URL. Errors -> redirect to app with `oidc_error__<user_source_id>=<code>` |
| GET | `/user-source/{user_source_uid}/sso/oauth2/openid_connect/callback/` | query `code`, `state`. Provider id from session (missing -> AuthProviderModelNotFound); verifies provider type name and user source uid match; consumes state; fetches user info; get-or-create user source user; 302 to the validated original URL with `user_source_oidc_token__<user_source_id>=<refresh token>`; errors `oidc_error__<id>=<code>` (AuthFlowError, DeactivatedUserException->USER_DEACTIVATED, DifferentAuthProvider, UnverifiedEmailFromProvider) |
The callback/error query param name prefixes are fields on the app provider types
(`callback_token_query_param_prefix`/`callback_error_query_param_prefix`): saml
`user_source_saml_token__` / `saml_error__`; openid_connect `user_source_oidc_token__` /
`oidc_error__`. Param names are used by frontend and by `is_callback_query_param`.

**Core user-source API (already in core; the types must satisfy it)**:
`GET/POST /application/{id}/user-sources/`; `GET /application/{id}/user-sources/roles/`;
`GET /application/{id}/list-user-source-users/` (query count/search; uses type.list_users);
`GET/PATCH/DELETE /user-source/{id}/`; `PATCH /user-source/{id}/move/`;
`POST /user-source/{id}/token-auth` (email+password -> access/refresh via `authenticate`);
`POST /user-source/{id}/force-token-auth` (editor impersonation); `POST /user-source-auth-refresh/`;
`POST /user-source-token-blacklist/`. Error codes: ERROR_USER_SOURCE_DOES_NOT_EXIST,
ERROR_USER_SOURCE_NOT_IN_SAME_APPLICATION, ERROR_AUTH_PROVIDER_TYPE_NOT_COMPATIBLE,
ERROR_AUTH_PROVIDER_TYPE_DOES_NOT_EXIST, ERROR_AUTH_PROVIDER_CANT_BE_CREATED,
ERROR_USER_SOURCE_IMPROPERLY_CONFIGURED, ERROR_INVALID_CREDENTIALS. Create/update body for
`local_baserow`: `{type:"local_baserow", name, integration_id, table_id, email_field_id,
name_field_id, role_field_id, auth_providers:[{type, domain?, enabled?, ...type fields}], before_id?}`;
response adds `user_count`, `user_count_updated_at`, `auth_providers` (private serializer for
editors; public serializer exposes `public_serializer_field_names` only: password provider
`is_configured`; OIDC `name, base_url`; SAML none; unauthenticated app visitors use these to render
login buttons).

### 2.4 Behaviour details

**User provisioning (instance level)** (`get_or_create_user_and_sign_in(provider, UserInfo)`, core base):
1. If `user_info.email_verified` is False -> `UnverifiedEmailFromProvider` (logged warning).
2. Existing active user found by email: if the user never logged in via this provider and setting
   `BASEROW_ALLOW_MULTIPLE_SSO_PROVIDERS_FOR_SAME_ACCOUNT` is false -> `DifferentAuthProvider`.
   Otherwise mark profile email verified, run sign-in action (adds user to `provider.users`), and
   accept workspace invitation if `workspace_invitation_token` given. Disabled user ->
   `DeactivatedUserException`.
3. No user: create via `CreateUserActionType` with name/email/language, password None,
   `auth_provider=provider`, `email_verified`, invitation token / link slug, and
   `join_invitation_link_workspace=False` (link only permits signup; user confirms joining later).
   Signup-disabled instance -> `DisabledSignupError`.

**OAuth2 details**:
- Common: `requests_oauthlib.OAuth2Session(client_id, redirect_uri=<callback>, scope=<scope>)`;
  authorization_url generates `state`; state + provider marker (`<model label_lower>:<id>`, because
  instance and app providers live in separate tables) stored in session keys `oauth_state`,
  `oauth_state_provider`; request data (query params) stored JSON in session key
  `oauth_request_data`, read back (popped) at callback. If storing `original` would push the
  signed session cookie over ~3900 bytes, drop `original` (log warning) rather than fail.
- Callback URL = `<OAUTH_BACKEND_URL (env BASEROW_OAUTH_BACKEND_URL, default PUBLIC_BACKEND_URL)>/api/sso/oauth2/callback/<id>/`
  for instance providers; app OIDC uses `<PUBLIC_BACKEND_URL>/api/user-source/<uid>/sso/oauth2/openid_connect/callback/`.
- Token exchange `fetch_token(access_token_url, code, client_secret)`, then GET user info URL
  with the token; ANY failure -> `AuthFlowError`.
- Name = user info `name`, fallback to email when blank.
- Presets:
  - google: auth `https://accounts.google.com/o/oauth2/v2/auth`; scopes openid, userinfo.email,
    userinfo.profile; token `https://www.googleapis.com/oauth2/v4/token`; userinfo
    `https://www.googleapis.com/oauth2/v1/userinfo`; email_verified from `verified_email` (default True).
  - github: auth `https://github.com/login/oauth/authorize`; scope `read:user,user:email`;
    token `https://github.com/login/oauth/access_token`; user `https://api.github.com/user`;
    emails `https://api.github.com/user/emails` (header `Authorization: token <access_token>`): pick the
    entry flagged primary (else first); take its email and `verified`; failure -> AuthFlowError.
  - gitlab: base_url configurable; paths `/oauth/authorize`, `/oauth/token`, `/api/v4/user`; scope
    `read_user`; email_verified = (`confirmed_at` not null) when key present, else True.
  - facebook: auth `https://www.facebook.com/dialog/oauth`; scope `email`; token
    `https://graph.facebook.com/oauth/access_token`; user `https://graph.facebook.com/me?fields=id,email,name`;
    apply requests-oauthlib `facebook_compliance_fix`; verification not reported -> True.
  - openid_connect: scopes `openid email profile`; endpoints from stored (discovered) URLs. If
    `use_id_token`: id_token required in token response else AuthFlowError; verify RS256 JWT
    signature using JWKS (fetched from jwks_url, cached 1h in `global_cache` under key containing the
    url, refetch once without cache when the `kid` is unknown), audience = client_id, issuer =
    stored issuer; claims read via the configured `*_attr_key`s. Otherwise read the same keys from
    the userinfo JSON. Name = "first last" (stripped; last only if `last_name_attr_key` set), fallback
    email. `email_verified`: only honoured when the identifier read with `email_attr_key` equals the
    standard `email` claim (compared after email normalization); claim may be a string ("true");
    default True; if identifier differs from `email` claim (e.g. Cognito user id) -> True.
- SSRF protection: setting `BASEROW_SSO_ALLOW_PRIVATE_ADDRESS` (default true). When false, outgoing
  requests to admin-configurable URLs (OIDC discovery, JWKS, OIDC/GitLab OAuth2 token & userinfo) must
  refuse private/internal addresses (original used the `advocate` library: function
  `get_sso_request_function()` returning a validating request function, and
  `enforce_sso_ssrf_protection(session)`); hard-coded providers (google/github/facebook) are exempt.
- Email verification notice for admins (UI text, see i18n) for SAML and OIDC.

**SAML details** (pysaml2 `saml2`; handler class `SamlAuthProviderHandler`, with overridable
`model_class` so the app-level handler reuses it with `SamlAppAuthProviderModel`):
- SP config: entityid = ACS URL; ACS endpoints (HTTP-Redirect and HTTP-POST) = the type's ACS absolute
  URL (`<PUBLIC_BACKEND_URL>/api/sso/saml/acs/` or `…/api/user-source/sso/saml/acs/`); IdP metadata
  provided inline from the provider; allow_unknown_attributes; allow_unsolicited true;
  authn requests not signed; want assertions-or-response signed true (one of them must be signed).
- Provider lookup from response: base64-decode, parse XML (defusedxml), read top-level
  `saml:Issuer` text, find enabled provider whose `metadata` contains issuer; no match ->
  InvalidSamlConfiguration; undecodable -> InvalidSamlResponse.
- Response validity: must have name_id, issuer, and a non-empty identity; else InvalidSamlResponse.
  Any other exception during parsing -> InvalidSamlResponse (logged).
- Attribute mapping: email = first value of attribute `email_attr_key`; first name from
  `first_name_attr_key`, last name from `last_name_attr_key` if present; name = "first last" stripped;
  legacy fallback attribute `user.name`; else name = email. Language/invitation data come from the
  RelayState query. Email considered verified (admin must require verified emails at IdP).
- Domain-based login: provider chosen by the email's domain (`domain` unique among SAML providers;
  for app SAML providers unique within the user source). With no email, only works when exactly one
  enabled provider exists.
- `is_verified` set True after first successful sign-in; pre_save reset when metadata changes.
- `export_serialized` of the SAML type adds relay_state_url / acs_url (admin UI shows them).

**URL validation / redirect safety** (`get_valid_frontend_url(requested, query_params,
default_frontend_urls, allow_any_path)` in `api/sso/utils.py` — behaviour required):
- Reject (fall back to default URL) requested URLs containing backslash, control chars, userinfo
  (`@` in netloc), or unparsable/invalid port.
- Relative URL -> prefixed with default frontend origin. Absolute URL accepted only if hostname equals
  an allowed frontend hostname (instance: `PUBLIC_WEB_FRONTEND_URL` host; app: any of the application's
  frontend URLs) and scheme http/https; never allow downgrade from https when the allowed URL is https;
  otherwise redirect to default (first allowed) URL.
- `allow_any_path=False` (apps): if the requested URL is not under the matching allowed URL's path
  prefix, reset to the allowed URL path, no query/fragment.
- Empty path -> allowed URL's path. Strip from the requested URL any query parameter whose name is an
  SSO callback param (`is_sso_callback_param`: any app auth provider type with prefix match on token/
  error prefixes) so a requested URL cannot forge a login result. Then add the given query params
  (replacing same-named ones). Instance default redirect = `<PUBLIC_WEB_FRONTEND_URL>/all-workspaces`;
  error page `/login/error`; SAML page `/login/saml`.
- `SsoLoginRequestSerializer.original`: only relative URLs accepted (absolute -> dropped).
  `BaseSsoLoginRequestSerializer` fields: `email` (normalized email, optional), `original` (str),
  `language` (2-10 chars, validated language, optional); the full one adds
  `workspace_invitation_token`, `workspace_invitation_link_slug`; None values dropped.
- Success redirect on instance flows: validated frontend URL + `token` (refresh token) and
  `user_session` (`sign_user_session(user.id, refresh_token)`).
- Helper `get_standardized_url(url)`: drop default ports (80 http/443 https), normalise path to leading
  slash without trailing slash (used for OIDC base_url uniqueness).

**App-level provider specifics**
- `LocalBaserowPasswordAppAuthProviderType` (`type="local_baserow_password"`): compatible with `local_baserow`
  user sources; only ONE per user source (`can_create_new_providers(user_source)` false if exists);
  request field `password_field_id` (int, nullable); public field `is_configured` (bool: password
  field set). `prepare_values` validates: table of the user source must be set (error code
  `missing_table`, "Please select a table before selecting this field."), field must exist
  (`invalid_field`, "The provided Id doesn't exist."), belong to the user source table ("The field with ID {id} is not related to the given table."), and be a `password` field type ("This field type can't be used as password."), all as RequestBodyValidationException on `password_field_id`. When the user source's table changes and the password field is on another table, the field is cleared (`after_user_source_update`). Import maps `password_field_id` via `id_mapping["database_fields"]`. `get_user_model_field_ids` supplies the password field id so the user model includes it. `authenticate(provider, email, password)`: looks up user by email (case-insensitive) in the table, checks the stored password hash with Django `check_password`; failure -> DRF `AuthenticationFailed("Your credentials are invalid.", "invalid_credentials")`. `get_or_create_user_and_sign_in` not supported (returns nothing).
- `SamlAppAuthProviderType` (`type="saml"`): compatible with `local_baserow`; sensitive_fields (stripped
  when exporting without sensitive data) `metadata, is_verified`; on import with null metadata -> "",
  null is_verified -> False; public fields: none; domain uniqueness validated within the user source.
  Callback prefixes above. `ACS`/login URL names as above.
- `OpenIdConnectAppAuthProviderType` (`type="openid_connect"`): compatible with `local_baserow`; sensitive
  `secret` (import with null -> ""); public fields `name, base_url`; `base_url` validated by hitting
  the discovery endpoint (400 field error code `invalid_url`, "The specified URL doesn't point to a valid provider of the provider type."); base_url standardised and unique within the user source (field error `base_url` code `duplicate_url`, "You cannot have two OIDC providers with the same base_url, please choose a unique URL for each OIDC provider."). Provides `get_pytest_params`/`apply_patch_pytest` helpers (fixture: base_url "http://example.com", discovery mocked) for tests.
- Nested provider validation errors in a user source create/update are returned as
  `ERROR_REQUEST_BODY_VALIDATION` with detail `{"auth_providers":[{}, {field errors}, ...]}` (one entry per provider in request order); provider creation failures inside create/update raise this.
- Providers are deleted+re-created when `auth_providers` is part of a user source update (core).

**Local Baserow user source type** (`type="local_baserow"`, `integration_type="local_baserow"`):
- Request fields: `table_id, email_field_id, name_field_id, role_field_id` (all nullable ints).
  "Configured" requires table, name_field, email_field, integration to be set, not trashed
  (table hierarchy not trashed), and the integration usable from the application.
- Allowed field types: email field -> `email`, `text`, `long_text`; name -> `email, text, long_text,
  number, uuid`; role -> `text, single_select, formula`. Errors (RequestBodyValidationException,
  per field key; codes `invalid_table`, `missing_table`, `invalid_field`): table must exist and be
  readable by the acting user (same message for missing and forbidden: "The table with ID {id} doesn't exist"), table must belong to the integration's workspace ("The table with ID {id} is not related to the given workspace."), fields belong to the table ("The field with ID {id} is not related to the given table."), field type check messages "This field type can't be used as email." / "…as name." / "…as a role.", "Please select a table before selecting this field." when no table. Changing the table resets email/name/role fields that were on the old table.
- uid generation (`gen_uid`) changes when table / email field / role field change (invalidates tokens).
- Users: rows of the table; `get_user(email=|user_id=)` (email case-insensitive, first match);
  missing/unconfigured/trashed-table -> `UserNotFound`. `list_users(count, search)` full-text via table
  default search mode, returns `UserSourceUser(user_source, row, row.id, name, email, role)`;
  unconfigured -> []. Reading requires the integration's authorized subject to have
  ReadDatabaseRowOperationType on the table.
- Role: if role field set -> its value (single select -> option value; otherwise string, stripped);
  else default role `"__user_source_<id>"`. `get_roles`: single select -> sorted distinct option values;
  text/formula -> sorted distinct non-null values in the table; no role field -> `[default role]`.
- `create_user(email, name, role=None)`: inserts a row (via `CreateRowsActionType`, acting as the
  integration's authorized subject) filling name/email (and role if provided and role field exists);
  failure -> UserSourceImproperlyConfigured("Error while creating the user").
  `get_or_create_user` = get by email else create (SSO provisioning).
- `authenticate(email, password)`: requires configured; uses the user source's single
  `local_baserow_password` provider (missing/unconfigured -> UserSourceImproperlyConfigured).
- User count: cached per user source (cache key `local_baserow_user_source_<id>_user_count`, value
  "count-timestamp", TTL `BASEROW_ENTERPRISE_USER_SOURCE_COUNTING_CACHE_TTL_SECONDS` default 7200);
  count = rows in the table; `update_user_count(user_sources=None)` recounts all configured sources
  (or the given queryset) and returns the count for the given one; `get_user_count(force_recount,
  update_if_uncached)`; any update of a local_baserow user source triggers a recount. Periodic recount
  scheduled by core using `BASEROW_ENTERPRISE_USER_SOURCE_COUNTING_TASK_INTERVAL_MINUTES` (default 15).
- Export/import: `table_id/email_field_id/name_field_id/role_field_id` remapped via
  `id_mapping["database_tables"]`/`["database_fields"]`; `integration_id` remapped (core); `uid` regenerated;
  auth providers exported/imported nested (sensitive fields stripped per provider type).
- Undo/redo: user source create/update/delete are core actions; provider values captured via
  `export_prepared_values` (password -> `{password_field_id}`).
- Trash: core `UserSource` trash type; nothing extra.
- Operations/permissions: none new (core `application.*user_source*` operations; SSO flow endpoints
  are anonymous). Admin auth-provider endpoints require staff (`IsAdminUser`).
- Signals/websockets: core `user_source_*` signals/ws; none new for auth providers.
- Celery: none required (user-count recount task exists in core). (Original had an hourly
  application-user-limit task — licensing, skip.)

### 2.5 Settings / env vars (enterprise settings module hook)
- `BASEROW_ALLOW_MULTIPLE_SSO_PROVIDERS_FOR_SAME_ACCOUNT` (bool, default false).
- `BASEROW_SSO_ALLOW_PRIVATE_ADDRESS` (bool, default true).
- `BASEROW_OAUTH_BACKEND_URL` -> `OAUTH_BACKEND_URL` (core setting, default PUBLIC_BACKEND_URL).
- `BASEROW_ENTERPRISE_USER_SOURCE_COUNTING_TASK_INTERVAL_MINUTES` (default 15) and
  `BASEROW_ENTERPRISE_USER_SOURCE_COUNTING_CACHE_TTL_SECONDS` (default 7200) — already referenced by core.
- Dependencies: `python3-saml`-style lib `pysaml2` (package `saml2`), `requests-oauthlib`, `PyJWT`
  (+cryptography for RS256), `defusedxml`, `advocate`-like SSRF-safe requests.

---------------------------------------------------------------------------------------------
## 3. Frontend (enterprise web-frontend module `baserow_enterprise`)

Core extension points (in `web-frontend/modules/core`): registries `authProvider`
(`authProviderTypes.js`: `BaseAuthProviderType`, `AuthProviderType`, `PasswordAuthProviderType`;
methods getIcon/getName/getProviderName/getAdminListComponent/getAdminSettingsFormComponent/
getLoginButtonComponent/getLoginActionComponent/populateLoginOptions/populate/canCreateNew/
handleServerError/getOrder), `appAuthProvider` (`appAuthProviderTypes.js`: `AppAuthProviderType`:
getLoginOptions, isConfigured, getAuthProviderCallbackQueryParamName(s), …ErrorQueryParamName,
formatAuthProviderCallbackError, getAuthProviderCallback, isDeactivated, name, component,
formComponent), `userSource` (`userSourceTypes.js`: `UserSourceType` name/image/formComponent/
getSummary/getLoginOptions/genUid/supportedTables/integrationType), `admin` registry
(`AuthProvidersType` admin page entry), `paidFeature`. Core stores `authProvider` (login options,
`getPasswordLoginEnabled`). The enterprise plugin registers its own Vuex module `authProviderAdmin`
(state items, nextProviderId; getters getType, getNextProviderId, isOneProviderEnabled; actions
fetchAll/create/update/delete/setEnabled/fetchNextProviderId) and a service `authProviderAdmin`
(GET/POST `/admin/auth-provider/`, GET/PATCH/DELETE `/admin/auth-provider/{id}/`, GET `…/next-id/`)
and `samlAuthProvider` service (GET `/sso/saml/login-url/?email&original`).

### 3.1 Routes / pages
- Admin page (registry `admin`, route from `routes.js`): "Authentication Providers" (page
  `pages/admin/authProviders.vue`): header + "Add provider" button opening a context listing creatable
  types (`CreateAuthProviderContext`); each type opens `CreateAuthProviderModal` with the type's settings
  form; list of existing providers as rows (`AuthProviderItem`: icon, display name via
  `getProviderName`, ⋮ menu with Edit/Delete (not for password), enable switch; switch disabled for the
  only enabled provider); skeleton loading state; empty state text; `UpdateSettingsAuthProviderModal`,
  `DeleteAuthProviderModal` (confirm).
- `/login/saml` (`login-saml`, page `loginWithSAML.vue`, layout `login`): email field -> calls
  login-url service -> redirects browser to returned URL; error "This domain is not configured with SAML SSO";
  when `domain_required` false the page redirects immediately to `default_redirect_url`; passes through
  `language`, `workspaceInvitationToken`, `invitationLinkSlug`, `original` as snake_case query params;
  link back to normal login if password login enabled.
- `/login/error` (`login-error`, `loginError.vue`): reads `?error=<code>` and shows
  "Something went wrong: <message>" (message from i18n key `loginError.<code>`, default message when
  unknown) plus help text and a link to login.
- Login page integration: OAuth2 types render `LoginButton` ("Continue with <name>", anchor to
  redirect URL, appends workspace invitation params from the route); SAML renders `SamlLoginAction`
  link "Login with SAML SSO" to `login-saml`. Icons per type (password key, SAML lock, Google,
  Facebook, GitHub, GitLab, OpenID), plus a "verified" icon for SAML providers with `is_verified`.
- Settings forms: `SamlSettingsForm` (domain, metadata textarea, read-only relay state + ACS URL,
  expandable "SAML Response Attributes" with email/first/last attr keys, "Default"/"Custom" badge,
  info notice); `OAuth2SettingsForm` (name, client id, secret, read-only callback URL
  `<publicWebFrontendUrl>/api/sso/oauth2/callback/<id or next id>/`); `GitLabSettingsForm` (+ base URL);
  `OpenIdConnectSettingsForm` (name, base URL w/ errors invalid/duplicate, client id, secret, "use id
  token" checkbox, attribute keys expandable, callback URL). Server errors mapped to fields
  (`handleServerError` of the types: ERROR_REQUEST_BODY_VALIDATION -> field errors;
  ERROR_INVALID_PROVIDER_URL -> baseUrl error).
- Application Builder editor: user source form `LocalBaserowUserSourceForm` (description, select
  integration/table, email field, name field, role field selects filtered by allowed types; tables
  exclude data-synced ones); app auth provider forms: `LocalBaserowPasswordAppAuthProviderForm`
  (password field select, only `password` field type), `CommonSamlSettingForm` (domain, metadata,
  attribute keys; read-only relay-state URL list and ACS URL `<publicBackendUrl>/api/user-source/sso/saml/acs/`, click to copy), `CommonOIDCSettingForm` (name, base URL, client id, secret,
  use id token, attribute keys; callback URLs list to register at the IdP), shown inside user source
  settings. App-visitor login components (used by `auth_form` element): `LocalBaserowAuthPassword`
  (email+password), `SamlAuthLink` ("{login} with SAML", asks "Provide your SAML account email" when
  multiple domains), `OIDCAuthLink` ("{login} with {provider}"). Login callback handling: core reads
  `getAuthProviderCallbackQueryParamNames(url)` to pick up the token param and
  `getAuthProviderCallbackErrorQueryParamName` for errors, maps error codes via `loginError.<code>`.
- Type details: userSource `local_baserow` summary text = "<integration> - <table> [- Not configured | - N users, updated <relative>]";
  `genUid` = `<id>_<table or 0>_<email field or 0>_<role field or 0>`; app provider types orders:
  password 10, saml 20, openid_connect 50. Password app provider: only one allowed. SAML/OIDC app
  providers: `getLoginOptions` returns domain / `{name, base_url}`. App SAML/OIDC type had a
  paid-feature `isDeactivated` check — remove (always available).

### 3.2 Registrations (plugin.js)
`$registry.register('authProvider', ...)` for password (enterprise variant overriding core with
list/admin component), saml, google, facebook, github, gitlab, openid_connect; `userSource`:
`local_baserow`; `appAuthProvider`: `local_baserow_password`, `saml`, `openid_connect`;
`admin`: AuthProvidersType; store module `authProviderAdmin`.

### 3.3 i18n (English, enterprise `locales/en.json`; one nesting level)
`authProviders`: title "Authentication Providers", noProviders "No authentication providers configured yet.", addProvider "Add provider".
`authProviderTypes`: password "Email and password authentication", saml "SSO SAML provider", ssoSamlProviderName "SSO SAML: {domain}", ssoSamlProviderNameUnconfigured "Unconfigured SSO SAML", ssoOIDCProviderNameUnconfigured "Unconfigured OpenId connect".
`editAuthProviderMenuContext`: edit "Edit", delete "Delete".
`createSettingsAuthProviderModal.title` "Add a new {type}"; `updateSettingsAuthProviderModal.title` "Edit {name}"; `deleteAuthProviderModal` title "Delete {name}", comment "Do you really want to delete this {type}?".
`samlSettingsForm`: domain "SAML Domain", domainPlaceholder "Insert the company domain name...", invalidDomain "Invalid domain name", domainAlreadyExists "A SAML provider for this domain already exists", metadata "Metadata", metadataPlaceholder "Paste the Identity Provider metadata...", invalidMetadata "Invalid XML metadata for the Identity Provider", relayStateUrl "Default Relay State URL", acsUrl "Single Sign On URL", providerIsVerified "The provider has been verified", samlResponseSettings "SAML Response Attributes", defaultAttrs "Default", customAttrs "Custom", emailAttrKey "Email", emailAttrKeyHelper "The email address that will be used as username for the user.", firstNameAttrKey "First name", firstNameAttrKeyHelper "The first name of the user or the full name if 'Last name' is not provided.", lastNameAttrKey "Last name", lastNameAttrKeyHelper "Last name of the user (optional). Clear this value to provide the full name via 'First name'.", emailVerificationNotice "Ensure your identity provider requires verified email addresses before authenticating users. SAML signatures authenticate the provider, not email ownership."
`loginWithSaml`: signInWithSaml "Login with SAML SSO", redirecting "Redirecting to the Identity Provider...", continueWithSaml "Continue to the SAML SSO provider", requestError "This domain is not configured with SAML SSO", loginText "Already have a password?".
`loginError`: title "Something went wrong:", loginText "Already have an account?", help "Please contact your administrator for help.", defaultErrorMessage "it was not possible to complete the SSO login flow.", errorInvalidSamlRequest "SAML request is invalid.", errorInvalidSamlResponse "SAML response is invalid.", errorUserDeactivated "user has been disabled.", errorProviderDoesNotExist "this authentication provider doesn't exist or is not available.", errorAuthFlowError "an error occurred during the authentication flow with the selected provider.", errorDifferentProvider "please use the provider that you originally signed up with.", errorUnverifiedEmail "the identity provider has not verified your email address. Please verify your email with the provider and try again.", errorWorkspaceInvitationEmailMismatch "your email address does not match with the invitation.", errorSignupDisabled "sign up has been disabled by the administrator.", errorInvitationLinkInvalid "the invite link is no longer valid." (original also had errorSsoFeatureNotActive and errorApplicationUserLimitReached "Login is temporarily unavailable. Please contact the website owner or try again later." — drop both).
`oauthSettingsForm`: providerName "Name", providerNamePlaceholder "Custom provider name", clientId "Client ID", clientIdPlaceholder "Provider's client ID", secret "Secret", secretPlaceholder "Provider's secret", baseUrl "URL", baseUrlPlaceholder "Provider's base URL", duplicateBaseUrl "The entered URL already exists in another provider", invalidBaseUrl "The entered URL is not a valid provider URL", useIdToken "Use id token to get user information", responseSettings "OIDC Response Attributes", defaultAttrs "Default", customAttrs "Custom", emailAttrKey "Email", emailAttrKeyHelper "The email address that will be used as username for the user. ", firstNameAttrKey "First name", lastNameAttrKey "Last Name", firstNameAttrKeyHelper/lastNameAttrKeyHelper (as SAML), callbackUrl "Callback URL", emailVerificationNotice "Ensure your identity provider requires verified email addresses before authenticating users. Baserow trusts the email address reported by the provider."
`loginButton.continueWith` "Continue with".
`localBaserowUserSourceType.notConfigured` "Not configured".
`localBaserowUserSourceForm`: description "Every row in the table is a user account. Please select the matching fields in the table. The email field will be used to identify.", emailFieldLabel "Select email field", emailFieldLabelPlaceholder "Select a field...", noFields "No fields", nameFieldLabel "Select name field", nameFieldPlaceholder "Select a field...", roleFieldLabel "Select role field", roleFieldPlaceholder "Select a field...".
`appAuthProviderType`: localBaserowPassword "Email/Password", commonSaml "Saml SSO", openIdConnect "OpenID Connect".
`localBaserowPasswordAppAuthProviderForm`: passwordFieldLabel "Select password field", noFields "No compatible fields".
`commonSamlSettingForm`: relayStateTitle "Default Relay State URL (Click to copy)", acsTitle "Single Sign On url (Click to copy)", addDomainNotice "Available when one or more domains have been added".
`commonOidcSettingForm`: callbackTitle "Callback URLs (Click to copy)", callbackHelperText "Add these URLs to your Openid connect provider redirect URI settings.", preview "Preview".
`samlAuthLink`: placeholderWithSaml "{login} with SAML", provideEmail "Provide your SAML account email", emailPlaceholder "Enter your email...".
`oidcAuthLink.placeholderWithOIDC` "{login} with {provider}".
Core keys `userSourceType.localBaserow` and `userSourceType.userCountSummary` ("{count} users, updated {lastUpdated}" style) are used; check core/enterprise locale for exact text.

---------------------------------------------------------------------------------------------
## 4. MCP / assistant tool surface
- `setup_user_source` (MCP `FunctionMCPTool`, group builder-edit, non read-only, non destructive; title
  "Set up a user source (can add a table or field)"; function in `builder/tools/user_sources.py`).
  Input: `builder_id`, `setup:{name (1-255), table_id XOR database_id, roles? (default ["Admin","Member","Viewer"], only when creating a table)}`.
  Behaviour: reuse an existing local_baserow user source on the given table (must have password login
  fully configured, else tool error); else with `database_id` create table "Users" with fields Name
  (primary), Email, Password, Role(single select, one option per role, blue) and one example row per role
  (`<slug-of-role>@example.com`); with `table_id` auto-detect email/name(/role) fields by type/name and add a
  Password field if missing (refuse if a non-password field is already named Password); create the user
  source (integration = builder's Local Baserow integration, auth provider `local_baserow_password`);
  make sure a login page exists (set `login_page_id`, else page at `/login` visible to all, else a new
  "Login" page at first free `/login[-n]`), with an `auth_form` element bound to the user source (existing
  auth forms with no user source get wired). Everything atomic; result keys `created_user_source` or
  `reused_user_source` (`{id,name,table_id}`), `table_id`, created pages, hint "Remember to set a password
  for each user before they can log in." Refuses when the set login page isn't visible to everyone.
- Via the editor UI/API, users can also: create/update/delete/reorder user sources, add/remove providers,
  list user source users with search, impersonate (force-token-auth), list roles.
- Admin-side: manage instance auth providers (REST above) — no MCP tools originally.

---------------------------------------------------------------------------------------------
## 5. Edge cases, validation, errors
- Never disable/delete the last enabled instance provider; password provider cannot be created/deleted.
- SAML domain uniqueness (instance: global; app: per user source); domain validated as valid domain.
- SAML response lacking name_id/issuer/identity, undecodable base64, unknown issuer -> mapped errors above.
- A SAML provider with unknown issuer substring match: lookup uses "metadata contains issuer" among
  enabled providers (document this behaviour; prefer stricter equality on entityID if implementing).
- OAuth2 state: missing, mismatched, wrong provider, or absent from session -> AuthFlowError; failed
  check does not consume the state.
- Email unverified from provider -> UnverifiedEmailFromProvider (instance and app level).
- Different auth provider rule (instance): existing user with another provider is refused unless the env flag set.
- Deactivated user -> USER_DEACTIVATED.
- App SSO: user source not found (404), improperly configured -> INVALID_SAML_REQUEST.
- OIDC discovery failures/timeouts -> ERROR_INVALID_PROVIDER_URL; JWKS fetch failures -> AuthFlowError.
- `original` URL too large for session cookie -> dropped silently.
- Role field etc. validation as listed; unconfigured user source returns no users and cannot authenticate.
- Trashed table/integration => user source treated as unconfigured, `get_user_model` raises ImproperlyConfigured.
- Secrets (`secret`, SAML `metadata`) are stripped on export-without-sensitive-data and re-imported as ""/False.
- Forbidden: embedding app token in URLs other than the whitelisted app URLs.

## 6. Test checklist
Backend (enterprise tests dir mirrors: `api/sso`, `api/admin/auth_provider`, `sso/`, `sso/saml`,
`sso/oauth2`, `integrations/common/{saml,oauth2}`, `integrations/local_baserow`):
- Admin CRUD per provider type (create/list/get/patch/delete, staff only, 401/403), field validation,
  last-enabled protection, next-id, ERROR_INVALID_PROVIDER_URL, SAML domain uniqueness and metadata validation, is_verified reset on metadata change.
- Login options output for each type (counts, default_redirect_url, domain_required, disabled providers hidden).
- SAML: login redirect (single/multiple domains, bad email, no providers), login-url endpoint, ACS
  success creating a new user, existing user, deactivated user, different provider, invalid/unknown response, RelayState params (language, invitation token/link), is_verified set, signup disabled.
  Needs fixtures: IdP metadata XML + signed response (the originals live under tests/fixtures/sso/saml; rebuild equivalents by generating an IdP key pair or mocking pysaml2 parse).
- OAuth2 (each preset): authorization URL contents, state storage/consumption (mismatch, other provider, replay), callback creating/finding users, email-verified handling for every provider (google verified_email, github primary email, gitlab confirmed_at, OIDC string "true"/missing/identifier≠email), id_token verification with JWKS caching/kid rotation retry, SSRF flag behaviour, session cookie-size `original` dropping, name fallback.
- URL validation util matrix (relative/absolute/userinfo/backslash/downgrade/path restriction/callback-param stripping/default ports).
- App-level: provider type CRUD via user source create/update (nested validation error shape), compatibility error, password provider rules (single, field validation, table change clears field, authenticate success/fail), SAML/OIDC app flows (login redirect, ACS/callback success sets `user_source_*_token__<id>`, error redirects with `*_error__<id>`, wrong user source uid, wrong provider type), user auto-creation row, sensitive field export/import, import id remapping, duplicate/export of application with user sources.
- Local Baserow user source: prepare_values validations, is_configured (trashed table/integration), get_user/list_users/search, roles (single select, text, default), authenticate, create_user, user count caching/recount, gen_uid, undo/redo of create/update/delete including auth providers, trash/restore.
- MCP `setup_user_source` tool scenarios (new table, existing table, reuse, refusals, atomic rollback).
Frontend: unit tests for each AuthProviderType / AppAuthProviderType / UserSourceType (names, orders, populateLoginOptions, callback param helpers, canCreateNew, summaries, handleServerError), SAML login page behaviour, admin store actions/getters, login button URL composition.

## 7. Dependencies / core hooks
- Everything named in 2.0 exists in core (MIT) today. Core must NOT import enterprise symbols;
  check these points where the original coupled core to enterprise/premium:
  - Core `baserow/core/user_sources/handler.py` uses setting `BASEROW_ENTERPRISE_USER_SOURCE_COUNTING_*` — rebuild must define these settings (defaults above) in a place always loaded.
  - Core user-source login endpoint renders `ApplicationUserLimitReached` via an APIException subclass — no enterprise dependency needed once the limit is dropped.
  - `app_auth_provider_type_registry.api_urls` and `auth_provider_type_registry.api_urls` must be imported after registrations (they are in `baserow/api/urls.py` and `user_sources/urls.py`); the enterprise `ready()` must register the types before URL import.
  - `baserow_enterprise.api.sso.utils.is_sso_callback_param` iterates `app_auth_provider_type_registry` using `AppAuthProviderType.is_callback_query_param` (core).
  - Premium dependency to REMOVE: `baserow_premium.license`/`application_user_usage` only for the limit — drop.
  - Builder `auth_form` element (enterprise `builder/elements`, `AuthFormElement`) is a separate feature (builder elements spec) that binds `user_source_id`; `builder/tools/login.py` depends on it, `CreatePageActionType`, `UpdateElementActionType`, `CreateElementActionType`, `UpdateApplicationActionType` (`login_page_id`).
  - Features constants `SSO`, `BUILDER_SSO` and frontend `$hasFeature(BUILDER_SSO)` checks: remove gating.
  - Frontend core must expose the `authProvider`, `appAuthProvider`, `userSource` registries and the `admin` registry entry mechanism, and the login page must iterate registered auth provider types' login button/action components (verify these exist in `web-frontend/modules/core/pages/login.vue`).
  - The enterprise admin URL group `admin/auth-provider/` lives in the enterprise API url conf (`path("admin/", …)`); core lacks admin auth-provider CRUD, so add the views (`AdminAuthProvidersView`, `AdminAuthProviderView`, `AdminNextAuthProviderIdView`) there.

## 8. Size & order
Backend (~14 items): (1) models+migrations (6 instance + SAML/OIDC mixins, 3 app models, user source/password provider), (2) `sso/utils` (SSRF helpers) + URL validation utilities + `SsoErrorCode`/`map_sso_exceptions`, (3) OAuth2 base mixin + 5 types, (4) SAML handler + type, (5) instance SSO views/urls/serializers, (6) admin auth-provider views/serializers, (7) local_baserow user source type, (8) password app provider type, (9) SAML app provider type + views, (10) OIDC app provider type + views, (11) registrations/settings, (12) MCP tool + builder tool helpers, (13) export/import behaviour, (14) tests+fixtures (~8k lines originally).
Frontend (~12 items): registries/types (instance + app + user source), admin store+service+page+modals+context, 4 settings forms, login button/action, SAML + error pages, user source/app provider forms and visitor login components, locales, tests.
Suggested order: models/migrations -> utils/URL validation -> OAuth2 mixin + Google/GitHub/GitLab/Facebook -> OIDC -> SAML -> admin API -> login options + frontend admin/login UI -> local_baserow user source + password provider -> app SAML/OIDC providers and flows -> builder UI forms -> MCP tool -> import/export hardening -> full tests.
