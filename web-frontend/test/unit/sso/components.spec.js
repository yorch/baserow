import { TestApp } from '@baserow/test/helpers/testApp'
import LoginButton from '@baserow/modules/sso/components/login/LoginButton'
import AuthProviderItem from '@baserow/modules/sso/components/admin/AuthProviderItem'
import SamlSettingsForm from '@baserow/modules/sso/components/forms/SamlSettingsForm'
import OAuth2SettingsForm from '@baserow/modules/sso/components/forms/OAuth2SettingsForm'
import GitLabSettingsForm from '@baserow/modules/sso/components/forms/GitLabSettingsForm'
import LocalBaserowAuthPassword from '@baserow/modules/sso/components/appAuth/LocalBaserowAuthPassword'

describe('sso components', () => {
  let testApp = null
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const registry = () => testApp.getRegistry()

  test('the login button links to the provider with the language', async () => {
    const wrapper = await testApp.mount(LoginButton, {
      props: {
        redirectUrl: 'https://backend.example.com/api/sso/oauth2/login/1/',
        name: 'Corp Google',
        icon: 'icon.svg',
      },
    })

    const link = wrapper.find('a.auth-provider-button')
    const url = new URL(link.attributes('href'))
    expect(url.pathname).toBe('/api/sso/oauth2/login/1/')
    expect(url.searchParams.get('language')).toBeTruthy()
    expect(link.text()).toContain('Corp Google')
  })

  test('the small login button only shows the name', async () => {
    const wrapper = await testApp.mount(LoginButton, {
      props: {
        redirectUrl: 'https://backend.example.com/login/1/',
        name: 'Corp',
        icon: 'icon.svg',
        small: true,
      },
    })

    expect(wrapper.text()).toBe('Corp')
  })

  test('the last enabled provider can not be disabled', async () => {
    const authProvider = { id: 2, type: 'saml', domain: 'a.com', enabled: true }
    testApp.store.commit('authProviderAdmin/SET_ITEMS', {
      saml: {
        type: 'saml',
        canDeleteExistingProviders: true,
        authProviders: [authProvider],
      },
    })

    const wrapper = await testApp.mount(AuthProviderItem, {
      props: {
        authProvider,
        authProviderType:
          testApp.store.getters['authProviderAdmin/getType']('saml'),
      },
    })

    expect(wrapper.find('.switch').classes()).toContain('switch--disabled')
    expect(wrapper.text()).toContain('authProviderTypes.ssoSamlProviderName')
  })

  test('the password provider has no menu', async () => {
    const authProvider = { id: 1, type: 'password', enabled: true }
    testApp.store.commit('authProviderAdmin/SET_ITEMS', {
      password: {
        type: 'password',
        canDeleteExistingProviders: false,
        authProviders: [authProvider],
      },
    })

    const wrapper = await testApp.mount(AuthProviderItem, {
      props: {
        authProvider,
        authProviderType:
          testApp.store.getters['authProviderAdmin/getType']('password'),
      },
    })

    expect(wrapper.find('.auth-provider-item__menu').exists()).toBe(false)
  })

  // The validation results are computed asynchronously.
  const setValues = async (wrapper, values) => {
    for (const [key, value] of Object.entries(values)) {
      // Like the inputs of the form do.
      wrapper.vm.v$.values[key].$model = value
    }
    await wrapper.vm.$nextTick()
  }

  const mountForm = (component, type, props = {}) =>
    testApp.mount(component, {
      props: {
        authProviders: {},
        authProviderType: registry().get('authProvider', type),
        ...props,
      },
    })

  test('the saml form is invalid without a domain and metadata', async () => {
    const wrapper = await mountForm(SamlSettingsForm, 'saml')

    await wrapper.vm.submit()

    expect(wrapper.emitted('submit')).toBeUndefined()
    expect(wrapper.vm.v$.values.domain.$error).toBe(true)
    expect(wrapper.vm.v$.values.metadata.$error).toBe(true)
  })

  test('the saml form submits the values', async () => {
    const wrapper = await mountForm(SamlSettingsForm, 'saml')
    await setValues(wrapper, { domain: 'example.com', metadata: '<xml/>' })

    await wrapper.vm.submit()

    const [values] = wrapper.emitted('submit')[0]
    expect(values).toMatchObject({
      domain: 'example.com',
      metadata: '<xml/>',
      email_attr_key: 'user.email',
      first_name_attr_key: 'user.first_name',
      last_name_attr_key: 'user.last_name',
    })
  })

  test('the saml form refuses an invalid or duplicated domain', async () => {
    const wrapper = await mountForm(SamlSettingsForm, 'saml', {
      authProviders: { saml: [{ id: 9, domain: 'taken.com' }] },
    })
    await setValues(wrapper, { metadata: '<xml/>' })

    for (const domain of ['not a domain', '-bad.com', 'nodots', 'taken.com']) {
      await setValues(wrapper, { domain })
      await wrapper.vm.submit()
      expect(wrapper.emitted('submit')).toBeUndefined()
    }

    // The provider that is edited keeps its own domain.
    const editing = await mountForm(SamlSettingsForm, 'saml', {
      authProviders: { saml: [{ id: 9, domain: 'taken.com' }] },
      authProvider: { id: 9, domain: 'taken.com' },
      defaultValues: { domain: 'taken.com', metadata: '<xml/>' },
    })
    await editing.vm.submit()
    expect(editing.emitted('submit')).toHaveLength(1)
  })

  test('the saml form shows the errors of the server', async () => {
    const wrapper = await mountForm(SamlSettingsForm, 'saml')

    wrapper.vm.serverErrors = { domain: [{ code: 'duplicate_domain' }] }
    await wrapper.vm.$nextTick()

    expect(wrapper.text()).toContain('samlSettingsForm.domainAlreadyExists')
  })

  test('the oauth2 form only has the common fields', async () => {
    const wrapper = await mountForm(OAuth2SettingsForm, 'google')
    await setValues(wrapper, {
      name: 'Google',
      client_id: 'id',
      secret: 'secret',
    })

    await wrapper.vm.submit()

    expect(wrapper.emitted('submit')[0][0]).toEqual({
      name: 'Google',
      client_id: 'id',
      secret: 'secret',
    })
  })

  test('the gitlab form needs the url of the instance', async () => {
    const wrapper = await mountForm(GitLabSettingsForm, 'gitlab')
    await setValues(wrapper, {
      name: 'GitLab',
      client_id: 'id',
      secret: 'secret',
    })

    await wrapper.vm.submit()
    expect(wrapper.emitted('submit')).toBeUndefined()

    await setValues(wrapper, { base_url: 'https://gitlab.example.com' })
    await wrapper.vm.submit()
    expect(wrapper.emitted('submit')[0][0]).toMatchObject({
      base_url: 'https://gitlab.example.com',
    })
  })

  test('the password login emits the credentials', async () => {
    const wrapper = await testApp.mount(LocalBaserowAuthPassword, { props: {} })

    expect(wrapper.find('button').attributes('disabled')).toBeDefined()
    await wrapper.find('input[type="email"]').setValue('a@example.com')
    await wrapper.find('input[type="password"]').setValue('secret')
    await wrapper.find('form').trigger('submit')

    expect(wrapper.emitted('login')[0]).toEqual([
      { email: 'a@example.com', password: 'secret' },
    ])
  })
})
