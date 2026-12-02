import flushPromises from 'flush-promises'
import { TestApp } from '@baserow/test/helpers/testApp'
import McpEndpointSettings from '@baserow/modules/core/components/settings/McpEndpointSettings.vue'

describe('McpEndpointSettings', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(async () => {
    await testApp.afterEach()
  })

  async function mount(endpointList = []) {
    testApp.mock.onGet('/mcp/oauth/connections/').reply(200, {
      mcp_url: 'https://api.example.com/mcp',
      connections: [],
    })
    testApp.mock.onGet('/mcp/endpoints/').reply(200, endpointList)
    const wrapper = await testApp.mount(McpEndpointSettings)
    await flushPromises()
    return wrapper
  }

  const oauth = (wrapper) => wrapper.find('.mcp-oauth-connections')
  const endpoints = (wrapper) => wrapper.find('[data-test="mcp-endpoint-list"]')
  const configOnly = (wrapper) =>
    wrapper.find('[data-test="mcp-endpoint-config-only"]')
  const tabs = (wrapper) =>
    wrapper.findAll(
      '.mcp-endpoint-settings__tabs > .tabs__header > .tabs__item'
    )

  test('warns that endpoints only work in config files', async () => {
    const wrapper = await mount()

    await tabs(wrapper)[1].trigger('click')

    expect(configOnly(wrapper).isVisible()).toBe(true)
    expect(configOnly(wrapper).text()).toContain(
      'mcpEndpointSettings.configOnlyMessage'
    )
  })

  test('switches between the OAuth and endpoint tabs', async () => {
    const wrapper = await mount()

    expect(tabs(wrapper).map((tab) => tab.text())).toEqual([
      'mcpEndpointSettings.oauthTab',
      'mcpEndpointSettings.endpointTab',
    ])
    expect(oauth(wrapper).isVisible()).toBe(true)
    expect(endpoints(wrapper).isVisible()).toBe(false)

    await tabs(wrapper)[1].trigger('click')

    expect(oauth(wrapper).isVisible()).toBe(false)
    expect(endpoints(wrapper).isVisible()).toBe(true)
  })

  test('opens the endpoints tab when the OAuth connections fail to load', async () => {
    testApp.mock.onGet('/mcp/oauth/connections/').reply(500)
    testApp.mock.onGet('/mcp/endpoints/').reply(200, [])
    const wrapper = await testApp.mount(McpEndpointSettings)
    await flushPromises()

    expect(endpoints(wrapper).isVisible()).toBe(true)
    expect(wrapper.find('.loading').exists()).toBe(false)
  })

  test('shows an admin endpoint without a workspace', async () => {
    const wrapper = await mount([
      {
        id: 5,
        name: 'Admin',
        key: 'k',
        scope: 'admin',
        workspace_id: null,
        workspace_name: null,
      },
    ])
    await tabs(wrapper)[1].trigger('click')

    expect(wrapper.find('[data-test="mcp-endpoint-target"]').text()).toBe(
      'mcpEndpoint.adminWorkspace'
    )
  })

  async function openCreateForm(wrapper) {
    await tabs(wrapper)[1].trigger('click')
    await wrapper.find('.button--primary').trigger('click')
    await flushPromises()
  }

  test('the admin option is hidden for users that are not staff', async () => {
    testApp.authenticate({ id: 1, username: 'a@b.c', is_staff: false })
    const wrapper = await mount()
    await openCreateForm(wrapper)

    expect(wrapper.find('[data-test="mcp-endpoint-admin"]').exists()).toBe(
      false
    )
  })

  test('staff can create an admin endpoint without a workspace', async () => {
    testApp.authenticate({ id: 1, username: 'a@b.c', is_staff: true })
    testApp.mock
      .onPost('/mcp/endpoints/', { name: 'Ops', scope: 'admin' })
      .reply(200, {
        id: 9,
        name: 'Ops',
        key: 'k',
        scope: 'admin',
        workspace_id: null,
        workspace_name: null,
      })
    const wrapper = await mount()
    await openCreateForm(wrapper)

    await wrapper.find('input.form-input__input').setValue('Ops')
    await wrapper.find('[data-test="mcp-endpoint-admin"] input').setValue(true)
    await wrapper.find('form').trigger('submit')
    await flushPromises()

    expect(testApp.mock.history.post).toHaveLength(1)
    expect(JSON.parse(testApp.mock.history.post[0].data)).toEqual({
      name: 'Ops',
      scope: 'admin',
    })
    expect(wrapper.find('[data-test="mcp-endpoint-target"]').text()).toBe(
      'mcpEndpoint.adminWorkspace'
    )
  })
})
