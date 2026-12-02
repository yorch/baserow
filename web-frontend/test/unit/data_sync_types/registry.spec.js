import { TestApp } from '@baserow/test/helpers/testApp'
import { RealtimePushPostgreSQLDataSyncType } from '@baserow/modules/data_sync_types/dataSyncTypes'

describe('data sync types registrations', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(async () => {
    await testApp.afterEach()
  })

  test('the data sync types are registered', () => {
    const registry = testApp.getRegistry()
    for (const type of [
      'local_baserow_table',
      'jira_issues',
      'github_issues',
      'gitlab_issues',
      'hubspot_contacts',
      'postgresql',
      'ical_calendar',
    ]) {
      expect(registry.exists('dataSync', type)).toBe(true)
    }
    expect(registry.get('dataSync', 'github_issues').getIconClass()).toBe(
      'iconoir-github'
    )
    expect(
      registry.get('dataSync', 'local_baserow_table').getFormComponent()
    ).not.toBeNull()
  })

  test('only the PostgreSQL type has a two-way sync strategy', () => {
    const registry = testApp.getRegistry()
    expect(registry.get('dataSync', 'postgresql')).toBeInstanceOf(
      RealtimePushPostgreSQLDataSyncType
    )
    expect(
      registry.get('dataSync', 'postgresql').getTwoWayDataSyncStrategy()
    ).toBe('realtime_push')
    expect(
      registry.get('dataSync', 'jira_issues').getTwoWayDataSyncStrategy()
    ).toBeNull()
    expect(registry.exists('twoWaySyncStrategy', 'realtime_push')).toBe(true)
    expect(
      registry.get('twoWaySyncStrategy', 'realtime_push').getDescription()
    ).toBe('twoWaySyncStrategy.realtimePushDescription')
  })

  test('the periodic configure page and notifications are registered', () => {
    const registry = testApp.getRegistry()
    const page = registry.get('configureDataSync', 'periodic-interval')
    expect(page.iconClass).toBe('iconoir-timer')
    expect(page.component).toBeTruthy()
    for (const type of [
      'periodic_data_sync_deactivated',
      'two_way_sync_update_failed',
      'two_way_sync_deactivated',
    ]) {
      const notificationType = registry.get('notification', type)
      expect(notificationType.getContentComponent()).toBeTruthy()
      expect(notificationType.getIconComponent()).toBeTruthy()
    }
  })
})
