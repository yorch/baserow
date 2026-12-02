import { AppAuthProviderType } from '@baserow/modules/core/appAuthProviderTypes'
import LocalBaserowPasswordAppAuthProviderForm from '@baserow/modules/sso/components/appAuth/LocalBaserowPasswordAppAuthProviderForm'
import CommonSamlSettingForm from '@baserow/modules/sso/components/appAuth/CommonSamlSettingForm'
import CommonOIDCSettingForm from '@baserow/modules/sso/components/appAuth/CommonOIDCSettingForm'
import LocalBaserowAuthPassword from '@baserow/modules/sso/components/appAuth/LocalBaserowAuthPassword'
import SamlAuthLink from '@baserow/modules/sso/components/appAuth/SamlAuthLink'
import OIDCAuthLink from '@baserow/modules/sso/components/appAuth/OIDCAuthLink'

// The error codes the backend redirects back with, see `SsoErrorCode`.
const KNOWN_CALLBACK_ERRORS = [
  'errorInvalidSamlRequest',
  'errorInvalidSamlResponse',
  'errorUserDeactivated',
  'errorProviderDoesNotExist',
  'errorAuthFlowError',
  'errorDifferentProvider',
  'errorUnverifiedEmail',
  'errorWorkspaceInvitationEmailMismatch',
  'errorInvitationLinkInvalid',
  'errorSignupDisabled',
]

/**
 * Finds the errors of the provider in the response of a failed user source
 * request. The errors of the providers are listed in the order of the providers
 * of the user source, an empty object meaning no error.
 */
export const getProviderServerErrors = (form, error) => {
  const data = error?.handler?.response?.data
  if (data?.error !== 'ERROR_REQUEST_BODY_VALIDATION') {
    return null
  }
  const providerErrors = data.detail?.auth_providers
  if (!Array.isArray(providerErrors)) {
    return null
  }
  const providers = form.userSource?.auth_providers || []
  const index = providers.findIndex(({ id }) => id === form.authProvider?.id)
  const errors = providerErrors[index]
  if (!errors || Object.keys(errors).length === 0) {
    return null
  }
  return errors
}

class SsoAppAuthProviderType extends AppAuthProviderType {
  /**
   * The prefixes of the query parameters the backend redirects back with.
   */
  get callbackTokenPrefix() {
    throw new Error('Must be set on the type.')
  }

  get callbackErrorPrefix() {
    throw new Error('Must be set on the type.')
  }

  getAuthProviderCallbackQueryParamName(userSource) {
    return `${this.callbackTokenPrefix}${userSource.id}`
  }

  getAuthProviderCallbackErrorQueryParamName(userSource) {
    return `${this.callbackErrorPrefix}${userSource.id}`
  }

  getAuthProviderCallbackQueryParamNames(url) {
    return [...url.searchParams.keys()].filter(
      (name) =>
        name.startsWith(this.callbackTokenPrefix) ||
        name.startsWith(this.callbackErrorPrefix)
    )
  }

  formatAuthProviderCallbackError(errorCode) {
    const { $i18n: i18n } = this.app
    // Only the known codes are translated, the query can't inject any text.
    const code = KNOWN_CALLBACK_ERRORS.includes(errorCode)
      ? errorCode
      : 'defaultErrorMessage'
    return { code, message: i18n.t(`loginError.${code}`) }
  }

  handleServerError(form, error) {
    const errors = getProviderServerErrors(form, error)
    if (!errors) {
      return false
    }
    form.serverErrors = errors
    return true
  }
}

export class LocalBaserowPasswordAppAuthProviderType extends AppAuthProviderType {
  static getType() {
    return 'local_baserow_password'
  }

  getName() {
    return this.app.$i18n.t('appAuthProviderType.localBaserowPassword')
  }

  getOrder() {
    return 10
  }

  get component() {
    return LocalBaserowAuthPassword
  }

  getAdminSettingsFormComponent() {
    return LocalBaserowPasswordAppAuthProviderForm
  }

  /**
   * The password provider is shown as a login form, it has no extra options.
   */
  getLoginOptions(authProvider) {
    return {}
  }

  isConfigured(authProvider) {
    return Boolean(authProvider.password_field_id)
  }

  /**
   * Only one password provider can be used per user source.
   */
  canCreateNew(authProviders) {
    return !authProviders[this.getType()]?.length
  }

  handleServerError(form, error) {
    const errors = getProviderServerErrors(form, error)
    if (!errors) {
      return false
    }
    form.serverErrors = errors
    return true
  }
}

export class SamlAppAuthProviderType extends SsoAppAuthProviderType {
  static getType() {
    return 'saml'
  }

  get callbackTokenPrefix() {
    return 'user_source_saml_token__'
  }

  get callbackErrorPrefix() {
    return 'saml_error__'
  }

  getName() {
    return this.app.$i18n.t('appAuthProviderType.commonSaml')
  }

  getOrder() {
    return 20
  }

  get component() {
    return SamlAuthLink
  }

  getAdminSettingsFormComponent() {
    return CommonSamlSettingForm
  }

  getLoginOptions(authProvider) {
    return authProvider.domain || ''
  }

  isConfigured(authProvider) {
    return Boolean(authProvider.metadata)
  }
}

export class OpenIdConnectAppAuthProviderType extends SsoAppAuthProviderType {
  static getType() {
    return 'openid_connect'
  }

  get callbackTokenPrefix() {
    return 'user_source_oidc_token__'
  }

  get callbackErrorPrefix() {
    return 'oidc_error__'
  }

  getName() {
    return this.app.$i18n.t('appAuthProviderType.openIdConnect')
  }

  getOrder() {
    return 50
  }

  get component() {
    return OIDCAuthLink
  }

  getAdminSettingsFormComponent() {
    return CommonOIDCSettingForm
  }

  getLoginOptions(authProvider) {
    return { name: authProvider.name, base_url: authProvider.base_url }
  }

  isConfigured(authProvider) {
    return Boolean(authProvider.base_url && authProvider.client_id)
  }
}
