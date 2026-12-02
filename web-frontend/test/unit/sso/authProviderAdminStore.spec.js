import { TestApp } from '@baserow/test/helpers/testApp'

const providerTypes = [
  {
    type: 'password',
    can_create_new: false,
    can_delete_existing: false,
    auth_providers: [{ id: 1, type: 'password', enabled: true }],
  },
  {
    type: 'saml',
    can_create_new: true,
    can_delete_existing: true,
    auth_providers: [
      { id: 2, type: 'saml', domain: 'example.com', enabled: false },
    ],
  },
  {
    type: 'not_registered',
    can_create_new: true,
    can_delete_existing: true,
    auth_providers: [],
  },
]

describe('authProviderAdmin store', () => {
  let testApp = null
  beforeEach(async () => {
    testApp = new TestApp()
    testApp.mock.onGet('/admin/auth-provider/').reply(200, {
      auth_provider_types: providerTypes,
    })
    testApp.mock.onGet('/admin/auth-provider/next-id/').reply(200, {
      next_provider_id: 3,
    })
    await testApp.store.dispatch('authProviderAdmin/fetchAll')
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const getter = (name, ...args) => {
    const value = testApp.store.getters[`authProviderAdmin/${name}`]
    return args.length ? value(...args) : value
  }

  test('fetches the types that are registered, ordered', () => {
    expect(getter('getAll').map(({ type }) => type)).toEqual([
      'password',
      'saml',
    ])
    expect(getter('getType', 'saml').authProviders).toHaveLength(1)
    expect(getter('getType', 'not_registered')).toBeUndefined()
    expect(getter('getType', 'password').canCreateNewProviders).toBe(false)
  })

  test('only one enabled provider can not be disabled', () => {
    expect(getter('isOneProviderEnabled')).toBe(true)
  })

  test('creates a provider and fetches the next id', async () => {
    testApp.mock
      .onPost('/admin/auth-provider/', { type: 'saml', domain: 'b.com' })
      .reply(200, { id: 3, type: 'saml', domain: 'b.com', enabled: true })

    await testApp.store.dispatch('authProviderAdmin/create', {
      type: 'saml',
      values: { domain: 'b.com' },
    })
    await testApp.store.dispatch('authProviderAdmin/fetchNextProviderId')

    expect(getter('getType', 'saml').authProviders).toHaveLength(2)
    expect(getter('getNextProviderId')).toBe(3)
    expect(getter('isOneProviderEnabled')).toBe(false)
  })

  test('updates and enables a provider', async () => {
    testApp.mock
      .onPatch('/admin/auth-provider/2/', { enabled: true })
      .reply(200, { id: 2, type: 'saml', domain: 'example.com', enabled: true })

    await testApp.store.dispatch('authProviderAdmin/setEnabled', {
      authProvider: { id: 2, type: 'saml' },
      enabled: true,
    })

    expect(getter('getType', 'saml').authProviders[0].enabled).toBe(true)
    expect(getter('isOneProviderEnabled')).toBe(false)
  })

  test('deletes a provider', async () => {
    testApp.mock.onDelete('/admin/auth-provider/2/').reply(204)

    await testApp.store.dispatch('authProviderAdmin/delete', {
      id: 2,
      type: 'saml',
    })

    expect(getter('getType', 'saml').authProviders).toHaveLength(0)
  })
})
