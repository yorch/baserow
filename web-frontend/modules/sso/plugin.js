import { defineNuxtPlugin } from '#app'
import { AdminType } from '@baserow/modules/core/adminTypes'
import {
  PasswordAuthProviderTypeOverride,
  SamlAuthProviderType,
  GoogleAuthProviderType,
  FacebookAuthProviderType,
  GitHubAuthProviderType,
  GitLabAuthProviderType,
  OpenIdConnectAuthProviderType,
} from '@baserow/modules/sso/authProviderTypes'
import { LocalBaserowUserSourceType } from '@baserow/modules/sso/userSourceTypes'
import {
  LocalBaserowPasswordAppAuthProviderType,
  SamlAppAuthProviderType,
  OpenIdConnectAppAuthProviderType,
} from '@baserow/modules/sso/appAuthProviderTypes'
import authProviderAdminStore from '@baserow/modules/sso/store/authProviderAdmin'

export class AuthProvidersAdminType extends AdminType {
  static getType() {
    return 'auth-providers'
  }

  getIconClass() {
    return 'iconoir-lock'
  }

  getName() {
    return this.app.$i18n.t('authProviders.title')
  }

  getRouteName() {
    return 'admin-auth-providers'
  }

  getOrder() {
    return 140
  }
}

export default defineNuxtPlugin({
  name: 'sso',
  dependsOn: ['core', 'store'],
  setup(nuxtApp) {
    const { $registry, $store } = nuxtApp
    const context = { app: nuxtApp }

    $store.registerModuleNuxtSafe('authProviderAdmin', authProviderAdminStore)

    $registry.register('admin', new AuthProvidersAdminType(context))

    // Replaces the password provider of the core with the one that is listed in
    // the admin page.
    $registry.register(
      'authProvider',
      new PasswordAuthProviderTypeOverride(context)
    )
    $registry.register('authProvider', new SamlAuthProviderType(context))
    $registry.register('authProvider', new GoogleAuthProviderType(context))
    $registry.register('authProvider', new FacebookAuthProviderType(context))
    $registry.register('authProvider', new GitHubAuthProviderType(context))
    $registry.register('authProvider', new GitLabAuthProviderType(context))
    $registry.register(
      'authProvider',
      new OpenIdConnectAuthProviderType(context)
    )

    $registry.register('userSource', new LocalBaserowUserSourceType(context))

    $registry.register(
      'appAuthProvider',
      new LocalBaserowPasswordAppAuthProviderType(context)
    )
    $registry.register('appAuthProvider', new SamlAppAuthProviderType(context))
    $registry.register(
      'appAuthProvider',
      new OpenIdConnectAppAuthProviderType(context)
    )
  },
})
