import { flushPromises } from '@vue/test-utils'

import { TestApp } from '@baserow/test/helpers/testApp'
import LocalBaserowTableDataSync from '@baserow/modules/data_sync_types/components/dataSync/LocalBaserowTableDataSync'

describe('LocalBaserowTableDataSync', () => {
  let testApp = null
  let mockServer = null

  beforeEach(async () => {
    testApp = new TestApp()
    mockServer = testApp.mockServer
    await mockServer.createAppAndWorkspaceWithMultipleTables([
      mockServer.createTable(1, 'First table'),
      mockServer.createTable(2, 'Second table'),
    ])
  })

  afterEach(async () => {
    await testApp.afterEach()
  })

  test('requires a table', async () => {
    const wrapper = await testApp.mount(LocalBaserowTableDataSync, {})
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submitted')).toBeUndefined()
    expect(wrapper.html()).toContain('error.requiredField')
  })

  test('restores the database, table and view when updating', async () => {
    testApp.mock
      .onGet('/database/views/table/2/')
      .reply(200, [{ id: 5, name: 'My view' }])

    const wrapper = await testApp.mount(LocalBaserowTableDataSync, {
      props: {
        update: true,
        defaultValues: { source_table_id: 2, source_table_view_id: 5 },
      },
    })
    await flushPromises()

    const html = wrapper.html()
    expect(html).toContain('Second table')
    expect(html).toContain('My view')

    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submitted')[0][0]).toEqual({
      source_table_id: 2,
      source_table_view_id: 5,
    })
  })

  test('a failing view request leaves the view empty', async () => {
    testApp.dontFailOnErrorResponses()
    testApp.mock.onGet('/database/views/table/1/').reply(404)

    const wrapper = await testApp.mount(LocalBaserowTableDataSync, {
      props: {
        defaultValues: { source_table_id: 1, source_table_view_id: null },
      },
    })
    await flushPromises()
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    expect(wrapper.emitted('submitted')[0][0]).toEqual({
      source_table_id: 1,
      source_table_view_id: null,
    })
  })
})
