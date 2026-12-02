import { TestApp } from '@baserow/test/helpers/testApp'
import { TimelineFieldRuleType } from '@baserow/modules/extra_views/timelineFieldRuleType'

describe('extra views view types', () => {
  let testApp = null
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const get = (type) => testApp.getRegistry().get('view', type)

  test('the three view types are registered with sharing and row modal', () => {
    for (const type of ['kanban', 'calendar', 'timeline']) {
      const viewType = get(type)
      expect(viewType.getType()).toBe(type)
      expect(viewType.canShare).toBe(true)
      expect(viewType.canShowRowModal()).toBe(true)
      expect(viewType.getPublicRoute()).toBe(`database-public-${type}-view`)
      expect(viewType.getIconClass()).toBe(`baserow-icon-${type}`)
    }
  })

  test('the timeline field rule namespace exists', () => {
    const registry = testApp.getRegistry()
    class Dummy extends TimelineFieldRuleType {
      static getType() {
        return 'dummy_rule'
      }
    }
    registry.register(
      'timelineFieldRules',
      new Dummy({ app: testApp.getApp() })
    )
    expect(registry.exists('timelineFieldRules', 'dummy_rule')).toBe(true)
    expect(
      registry
        .get('timelineFieldRules', 'dummy_rule')
        .getTimelineFieldRuleComponent()
    ).toBeNull()
  })

  test('always visible fields', () => {
    expect(
      get('kanban').getAlwaysVisibleFieldIds({
        single_select_field: 1,
        card_cover_image_field: 2,
      })
    ).toEqual([1, 2])
    expect(get('calendar').getAlwaysVisibleFieldIds({ date_field: 3 })).toEqual(
      [3]
    )
    expect(
      get('timeline').getAlwaysVisibleFieldIds({
        start_date_field: 4,
        end_date_field: 5,
      })
    ).toEqual([4, 5])
  })

  test('updated asks for a refresh only when the grouping field changes', () => {
    expect(
      get('kanban').updated(
        {},
        { single_select_field: 2 },
        { single_select_field: 1 }
      )
    ).toBe(true)
    expect(
      get('kanban').updated(
        {},
        { single_select_field: 1 },
        { single_select_field: 1 }
      )
    ).toBe(false)
    expect(
      get('calendar').updated({}, { date_field: 2 }, { date_field: 1 })
    ).toBe(true)
    expect(
      get('calendar').updated({}, { date_field: 1 }, { date_field: 1 })
    ).toBe(false)
  })

  test('the calendar is shared when the ical feed is shared', () => {
    const calendar = get('calendar')
    expect(calendar.isShared({ public: false, ical_public: true })).toBe(true)
    expect(calendar.isShared({ public: true, ical_public: false })).toBe(true)
    expect(calendar.isShared({ public: false, ical_public: false })).toBe(false)
    expect(calendar.getAdditionalCreateShareLinkOptions()).toHaveLength(1)
    expect(calendar.getAdditionalDisableSharedLinkOptions()).toHaveLength(1)
    expect(calendar.getAdditionalSharingSections()).toHaveLength(1)
  })

  test('the timeline can only fetch with two compatible date fields', () => {
    const timeline = get('timeline')
    const fields = [
      { id: 1, type: 'date', date_include_time: false },
      { id: 2, type: 'date', date_include_time: false },
      { id: 3, type: 'date', date_include_time: true },
      { id: 4, type: 'text' },
    ]
    const can = (start, end) =>
      timeline.canFetch(
        {},
        {},
        { start_date_field: start, end_date_field: end },
        fields
      )
    expect(can(1, 2)).toBe(true)
    expect(can(1, 3)).toBe(false)
    expect(can(1, 4)).toBe(false)
    expect(can(null, 2)).toBe(false)
  })

  test('the stores of the views are registered', () => {
    const state = testApp.getStore().state
    expect(state['page/view/kanban']).toBeDefined()
    expect(state['page/view/calendar']).toBeDefined()
    expect(state['page/view/timeline']).toBeDefined()
    expect(state['template/view/kanban']).toBeDefined()
  })
})
