import { flushPromises } from '@vue/test-utils'

import { TestApp } from '@baserow/test/helpers/testApp'
import ConfigureDataSyncPeriodicInterval from '@baserow/modules/data_sync_types/components/dataSync/ConfigureDataSyncPeriodicInterval'
import DataSyncPeriodicIntervalForm from '@baserow/modules/data_sync_types/components/dataSync/DataSyncPeriodicIntervalForm'
import {
  localMinuteToUtcWhen,
  utcTimeToLocal,
} from '@baserow/modules/data_sync_types/utils/periodicInterval'

describe('periodic data sync interval', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(async () => {
    await testApp.afterEach()
  })

  const props = {
    database: { id: 1 },
    table: { id: 2, data_sync: { id: 42 } },
  }

  test('the form shows the UTC time as local time and reports it back as UTC', async () => {
    const wrapper = await testApp.mount(DataSyncPeriodicIntervalForm, {
      props: { defaultValues: { interval: 'DAILY', when: '08:30:00' } },
    })
    const input = wrapper.find('input[type="time"]')
    expect(input.attributes('value')).toBe(utcTimeToLocal('08:30:00'))
  })

  test('manual has no time and reports a null when', async () => {
    const wrapper = await testApp.mount(DataSyncPeriodicIntervalForm, {
      props: { defaultValues: { interval: 'MANUAL', when: null } },
    })
    expect(wrapper.find('input').exists()).toBe(true)
    expect(wrapper.find('input[type="time"]').exists()).toBe(false)
    expect(wrapper.find('input[type="number"]').exists()).toBe(false)
  })

  test('hourly asks for the minute and reports it as UTC', async () => {
    const wrapper = await testApp.mount(DataSyncPeriodicIntervalForm, {
      props: { defaultValues: { interval: 'HOURLY', when: '00:00:00' } },
    })
    expect(wrapper.find('input[type="time"]').exists()).toBe(false)
    await wrapper.find('input[type="number"]').setValue('15')
    expect(wrapper.emitted('values-changed').at(-1)[0]).toEqual({
      interval: 'HOURLY',
      when: localMinuteToUtcWhen(15),
    })
  })

  test('the page loads and saves the interval', async () => {
    testApp.mock.onGet('/data-sync/42/periodic-interval/').reply(200, {
      interval: 'DAILY',
      when: '08:30:00',
      automatically_deactivated: true,
    })
    const patched = []
    testApp.mock.onPatch('/data-sync/42/periodic-interval/').reply((config) => {
      patched.push(JSON.parse(config.data))
      return [
        200,
        {
          interval: 'DAILY',
          when: '08:30:00',
          automatically_deactivated: false,
        },
      ]
    })

    const wrapper = await testApp.mount(ConfigureDataSyncPeriodicInterval, {
      props,
    })
    await flushPromises()
    expect(wrapper.html()).toContain(
      'configureDataSyncPeriodicInterval.deactivated'
    )

    await wrapper.find('button').trigger('click')
    await flushPromises()

    expect(patched).toEqual([{ interval: 'DAILY', when: '08:30:00' }])
    expect(wrapper.html()).not.toContain(
      'configureDataSyncPeriodicInterval.deactivatedTitle'
    )
  })

  test('shows the error when the user has no permission', async () => {
    testApp.dontFailOnErrorResponses()
    testApp.mock.onGet('/data-sync/42/periodic-interval/').reply(401, {
      error: 'ERROR_NO_PERMISSION_TO_PERIODIC_DATA_SYNC',
      detail: 'No permission',
    })

    const wrapper = await testApp.mount(ConfigureDataSyncPeriodicInterval, {
      props,
    })
    await flushPromises()
    expect(wrapper.find('button').exists()).toBe(false)
    expect(wrapper.find('.alert').exists()).toBe(true)
  })
})
