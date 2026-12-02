import {
  AuthProviderType,
  PasswordAuthProviderType,
} from '@baserow/modules/core/authProviderTypes'
import SamlIcon from '@baserow/modules/sso/assets/images/providers/saml.svg?url'
import GoogleIcon from '@baserow/modules/sso/assets/images/providers/google.svg?url'
import FacebookIcon from '@baserow/modules/sso/assets/images/providers/facebook.svg?url'
import GitHubIcon from '@baserow/modules/sso/assets/images/providers/github.svg?url'
import GitLabIcon from '@baserow/modules/sso/assets/images/providers/gitlab.svg?url'
import OpenIdIcon from '@baserow/modules/sso/assets/images/providers/openid.svg?url'
import LoginButton from '@baserow/modules/sso/components/login/LoginButton'
import SamlLoginAction from '@baserow/modules/sso/components/login/SamlLoginAction'
import AuthProviderListItems from '@baserow/modules/sso/components/admin/AuthProviderListItems'
import SamlSettingsForm from '@baserow/modules/sso/components/forms/SamlSettingsForm'
import OAuth2SettingsForm from '@baserow/modules/sso/components/forms/OAuth2SettingsForm'
import GitLabSettingsForm from '@baserow/modules/sso/components/forms/GitLabSettingsForm'
import OpenIdConnectSettingsForm from '@baserow/modules/sso/components/forms/OpenIdConnectSettingsForm'

/**
 * Maps the field errors of a failed provider request to the form fields. The
 * backend answers with `ERROR_REQUEST_BODY_VALIDATION` and, for the discovery of
 * an OpenID Connect provider, with `ERROR_INVALID_PROVIDER_URL`.
 */
const mapFieldErrors = (form, error, fieldNames) => {
  const response = error?.handler?.response
  const code = response?.data?.error
  if (
    code === 'ERROR_INVALID_PROVIDER_URL' &&
    fieldNames.includes('base_url')
  ) {
    form.serverErrors = { base_url: [{ code: 'invalid_url' }] }
    return true
  }
  if (code !== 'ERROR_REQUEST_BODY_VALIDATION') {
    return false
  }
  const detail = response.data.detail || {}
  const errors = {}
  for (const name of fieldNames) {
    if (detail[name]) {
      errors[name] = detail[name]
    }
  }
  if (Object.keys(errors).length === 0) {
    return false
  }
  form.serverErrors = errors
  return true
}

/**
 * Replaces the core password provider with one that has the admin list entry, so
 * that it's shown next to the other providers.
 */
export class PasswordAuthProviderTypeOverride extends PasswordAuthProviderType {
  getAdminListComponent() {
    return AuthProviderListItems
  }

  getProviderName(provider) {
    return this.getName()
  }

  getOrder() {
    return 1
  }
}

export class SamlAuthProviderType extends AuthProviderType {
  static getType() {
    return 'saml'
  }

  getIcon() {
    return SamlIcon
  }

  getName() {
    return this.app.$i18n.t('authProviderTypes.saml')
  }

  getProviderName(provider) {
    if (provider?.domain) {
      return this.app.$i18n.t('authProviderTypes.ssoSamlProviderName', {
        domain: provider.domain,
      })
    }
    return this.app.$i18n.t('authProviderTypes.ssoSamlProviderNameUnconfigured')
  }

  getAdminListComponent() {
    return AuthProviderListItems
  }

  getAdminSettingsFormComponent() {
    return SamlSettingsForm
  }

  getLoginActionComponent() {
    return SamlLoginAction
  }

  handleServerError(form, error) {
    return mapFieldErrors(form, error, [
      'domain',
      'metadata',
      'email_attr_key',
      'first_name_attr_key',
      'last_name_attr_key',
    ])
  }

  getOrder() {
    return 5
  }
}

class OAuth2ProviderType extends AuthProviderType {
  getLoginButtonComponent() {
    return LoginButton
  }

  getProviderName(provider) {
    return provider?.name || this.getName()
  }

  getAdminListComponent() {
    return AuthProviderListItems
  }

  getAdminSettingsFormComponent() {
    return OAuth2SettingsForm
  }

  handleServerError(form, error) {
    return mapFieldErrors(form, error, ['name', 'client_id', 'secret'])
  }
}

export class GoogleAuthProviderType extends OAuth2ProviderType {
  static getType() {
    return 'google'
  }

  getIcon() {
    return GoogleIcon
  }

  getName() {
    return this.app.$i18n.t('authProviderTypes.google')
  }

  getOrder() {
    return 10
  }
}

export class FacebookAuthProviderType extends OAuth2ProviderType {
  static getType() {
    return 'facebook'
  }

  getIcon() {
    return FacebookIcon
  }

  getName() {
    return this.app.$i18n.t('authProviderTypes.facebook')
  }

  getOrder() {
    return 20
  }
}

export class GitHubAuthProviderType extends OAuth2ProviderType {
  static getType() {
    return 'github'
  }

  getIcon() {
    return GitHubIcon
  }

  getName() {
    return this.app.$i18n.t('authProviderTypes.github')
  }

  getOrder() {
    return 30
  }
}

export class GitLabAuthProviderType extends OAuth2ProviderType {
  static getType() {
    return 'gitlab'
  }

  getIcon() {
    return GitLabIcon
  }

  getName() {
    return this.app.$i18n.t('authProviderTypes.gitlab')
  }

  getAdminSettingsFormComponent() {
    return GitLabSettingsForm
  }

  handleServerError(form, error) {
    return mapFieldErrors(form, error, [
      'name',
      'base_url',
      'client_id',
      'secret',
    ])
  }

  getOrder() {
    return 40
  }
}

export class OpenIdConnectAuthProviderType extends OAuth2ProviderType {
  static getType() {
    return 'openid_connect'
  }

  getIcon() {
    return OpenIdIcon
  }

  getName() {
    return this.app.$i18n.t('authProviderTypes.openIdConnect')
  }

  getProviderName(provider) {
    return (
      provider?.name ||
      this.app.$i18n.t('authProviderTypes.ssoOIDCProviderNameUnconfigured')
    )
  }

  getAdminSettingsFormComponent() {
    return OpenIdConnectSettingsForm
  }

  handleServerError(form, error) {
    return mapFieldErrors(form, error, [
      'name',
      'base_url',
      'client_id',
      'secret',
      'use_id_token',
      'email_attr_key',
      'first_name_attr_key',
      'last_name_attr_key',
    ])
  }

  getOrder() {
    return 50
  }
}
