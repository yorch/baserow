import { TestApp } from '@baserow/test/helpers/testApp'

describe('sso registrations', () => {
  let testApp = null
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const registry = () => testApp.getRegistry()

  test('the auth provider types are registered', () => {
    for (const type of [
      'password',
      'saml',
      'google',
      'facebook',
      'github',
      'gitlab',
      'openid_connect',
    ]) {
      expect(registry().exists('authProvider', type)).toBe(true)
    }
  })

  test('the password provider is listed in the admin page', () => {
    const password = registry().get('authProvider', 'password')
    expect(password.getAdminListComponent()).not.toBeNull()
    expect(password.canCreateNew({ password: [{ id: 1 }] })).toBe(false)
    expect(password.canCreateNew({})).toBe(true)
  })

  test('only the oauth2 types have a login button, only saml a login action', () => {
    for (const type of ['google', 'facebook', 'github', 'gitlab']) {
      const providerType = registry().get('authProvider', type)
      expect(providerType.getLoginButtonComponent()).not.toBeNull()
      expect(providerType.getLoginActionComponent()).toBeNull()
    }
    const saml = registry().get('authProvider', 'saml')
    expect(saml.getLoginButtonComponent()).toBeNull()
    expect(saml.getLoginActionComponent()).not.toBeNull()
  })

  test('the saml provider names', () => {
    const saml = registry().get('authProvider', 'saml')
    expect(saml.getProviderName({ domain: 'example.com' })).toBe(
      'authProviderTypes.ssoSamlProviderName'
    )
    expect(saml.getProviderName({ domain: '' })).toBe(
      'authProviderTypes.ssoSamlProviderNameUnconfigured'
    )
  })

  test('oauth2 providers are named after their name', () => {
    const google = registry().get('authProvider', 'google')
    expect(google.getProviderName({ name: 'My Google' })).toBe('My Google')
    expect(registry().get('authProvider', 'openid_connect').getOrder()).toBe(50)
  })

  test('the server errors are mapped to the form fields', () => {
    const form = { serverErrors: {} }
    const error = (data) => ({ handler: { response: { data } } })
    const gitlab = registry().get('authProvider', 'gitlab')

    expect(
      gitlab.handleServerError(
        form,
        error({
          error: 'ERROR_REQUEST_BODY_VALIDATION',
          detail: { client_id: [{ code: 'required' }], other: [{}] },
        })
      )
    ).toBe(true)
    expect(Object.keys(form.serverErrors)).toEqual(['client_id'])

    const oidc = registry().get('authProvider', 'openid_connect')
    expect(
      oidc.handleServerError(
        form,
        error({ error: 'ERROR_INVALID_PROVIDER_URL' })
      )
    ).toBe(true)
    expect(form.serverErrors.base_url[0].code).toBe('invalid_url')

    expect(
      oidc.handleServerError(form, error({ error: 'ERROR_SOMETHING_ELSE' }))
    ).toBe(false)
  })

  test('the admin entry is registered', () => {
    const adminType = registry().get('admin', 'auth-providers')
    expect(adminType.getRouteName()).toBe('admin-auth-providers')
  })
})

describe('local baserow user source type', () => {
  let testApp = null
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const userSourceType = () =>
    testApp.getRegistry().get('userSource', 'local_baserow')

  test('the uid is the same as the one of the backend', () => {
    expect(
      userSourceType().genUid({
        id: 3,
        table_id: 5,
        email_field_id: 7,
        role_field_id: 9,
      })
    ).toBe('3_5_7_9')
    expect(userSourceType().genUid({ id: 3 })).toBe('3_0_0_0')
  })

  test('the user source is configured with a table, an email and a name', () => {
    const configured = {
      integration_id: 1,
      table_id: 2,
      email_field_id: 3,
      name_field_id: 4,
    }
    expect(userSourceType().isConfigured(configured)).toBe(true)
    for (const key of Object.keys(configured)) {
      expect(
        userSourceType().isConfigured({ ...configured, [key]: null })
      ).toBe(false)
    }
  })

  test('the summary tells when the user source is not configured', () => {
    const summary = userSourceType().getSummary({
      id: 1,
      application_id: 999,
      integration_id: 1,
    })
    expect(summary).toBe('localBaserowUserSourceType.notConfigured')
  })

  test('the login options come from the configured providers', () => {
    const options = userSourceType().getLoginOptions({
      auth_providers: [
        { type: 'local_baserow_password', password_field_id: 4 },
        { type: 'local_baserow_password', password_field_id: null },
        { type: 'saml', domain: 'example.com', metadata: '<xml/>' },
        { type: 'saml', domain: 'other.com', metadata: '' },
        {
          type: 'openid_connect',
          name: 'Corp',
          base_url: 'https://oidc.example.com',
          client_id: 'abc',
        },
        { type: 'unknown' },
      ],
    })

    expect(options).toEqual({
      local_baserow_password: [{}],
      saml: ['example.com'],
      openid_connect: [{ name: 'Corp', base_url: 'https://oidc.example.com' }],
    })
  })

  test('the type is compatible with the app auth providers', () => {
    const registry = testApp.getRegistry()
    const orders = ['local_baserow_password', 'saml', 'openid_connect'].map(
      (type) => registry.get('appAuthProvider', type).getOrder()
    )
    expect(orders).toEqual([10, 20, 50])
  })
})

describe('app auth provider types', () => {
  let testApp = null
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const get = (type) => testApp.getRegistry().get('appAuthProvider', type)

  test('only one password provider can be created', () => {
    const password = get('local_baserow_password')
    expect(password.canCreateNew({})).toBe(true)
    expect(password.canCreateNew({ local_baserow_password: [] })).toBe(true)
    expect(password.canCreateNew({ local_baserow_password: [{ id: 1 }] })).toBe(
      false
    )
  })

  test('the callback parameters are the ones of the backend', () => {
    const saml = get('saml')
    const oidc = get('openid_connect')
    expect(saml.getAuthProviderCallbackQueryParamName({ id: 4 })).toBe(
      'user_source_saml_token__4'
    )
    expect(saml.getAuthProviderCallbackErrorQueryParamName({ id: 4 })).toBe(
      'saml_error__4'
    )
    expect(oidc.getAuthProviderCallbackQueryParamName({ id: 4 })).toBe(
      'user_source_oidc_token__4'
    )
    expect(oidc.getAuthProviderCallbackErrorQueryParamName({ id: 4 })).toBe(
      'oidc_error__4'
    )

    const url = new URL(
      'https://app.example.com/?user_source_saml_token__4=t&oidc_error__2=x&a=b'
    )
    expect(saml.getAuthProviderCallbackQueryParamNames(url)).toEqual([
      'user_source_saml_token__4',
    ])
    expect(oidc.getAuthProviderCallbackQueryParamNames(url)).toEqual([
      'oidc_error__2',
    ])
  })

  test('a token is accepted only once and never together with an error', () => {
    const saml = get('saml')
    const userSource = { id: 4 }

    const token = saml.getAuthProviderCallback(
      userSource,
      new URL('https://app.example.com/?user_source_saml_token__4=abc')
    )
    expect(token.token).toBe('abc')
    expect(token.queryParamNames).toEqual(['user_source_saml_token__4'])

    expect(
      saml.getAuthProviderCallback(
        userSource,
        new URL(
          'https://app.example.com/?user_source_saml_token__4=a&user_source_saml_token__4=b'
        )
      )
    ).toBeNull()
    expect(
      saml.getAuthProviderCallback(
        userSource,
        new URL(
          'https://app.example.com/?user_source_saml_token__4=a&saml_error__4=errorAuthFlowError'
        )
      )
    ).toBeNull()
    // The token of another user source is ignored.
    expect(
      saml.getAuthProviderCallback(
        userSource,
        new URL('https://app.example.com/?user_source_saml_token__5=abc')
      )
    ).toBeNull()
  })

  test('only the known error codes are translated', () => {
    const saml = get('saml')

    expect(
      saml.formatAuthProviderCallbackError('errorAuthFlowError').code
    ).toBe('errorAuthFlowError')
    expect(saml.formatAuthProviderCallbackError('<script>').code).toBe(
      'defaultErrorMessage'
    )
  })

  test('the errors of a provider are found by its position', () => {
    const saml = get('saml')
    const error = {
      handler: {
        response: {
          data: {
            error: 'ERROR_REQUEST_BODY_VALIDATION',
            detail: {
              auth_providers: [{}, { domain: [{ code: 'duplicate_domain' }] }],
            },
          },
        },
      },
    }
    const userSource = { auth_providers: [{ id: 10 }, { id: 11 }] }

    const first = { userSource, authProvider: { id: 10 }, serverErrors: {} }
    expect(saml.handleServerError(first, error)).toBe(false)

    const second = { userSource, authProvider: { id: 11 }, serverErrors: {} }
    expect(saml.handleServerError(second, error)).toBe(true)
    expect(second.serverErrors.domain[0].code).toBe('duplicate_domain')
  })

  test('configured providers', () => {
    expect(get('local_baserow_password').isConfigured({})).toBe(false)
    expect(
      get('local_baserow_password').isConfigured({ password_field_id: 1 })
    ).toBe(true)
    expect(get('saml').isConfigured({ metadata: '' })).toBe(false)
    expect(get('saml').isConfigured({ metadata: '<xml/>' })).toBe(true)
    expect(
      get('openid_connect').isConfigured({
        base_url: 'https://a.example.com',
        client_id: 'x',
      })
    ).toBe(true)
  })
})
