import { nextTick } from 'vue'
import { flushPromises } from '@vue/test-utils'
import { TestApp } from '@baserow/test/helpers/testApp'
import CalendarMonthDay from '@baserow/modules/extra_views/components/calendar/CalendarMonthDay'
import CalendarSharingIcalSlugSection from '@baserow/modules/extra_views/components/calendar/CalendarSharingIcalSlugSection'
import TimelineGridRowFieldRules from '@baserow/modules/extra_views/components/timeline/TimelineGridRowFieldRules'
import TimelineDateSettingsForm from '@baserow/modules/extra_views/components/timeline/TimelineDateSettingsForm'
import { TimelineFieldRuleType } from '@baserow/modules/extra_views/timelineFieldRuleType'

const fields = [{ id: 1, name: 'Name', type: 'text', primary: true }]

const card = (id) => ({
  id,
  field_1: `Row ${id}`,
  _: { matchSearch: true, metadata: {} },
})

describe('CalendarMonthDay', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const mount = (props) =>
    testApp.mount(CalendarMonthDay, {
      props: {
        day: '2024-03-05',
        month: 2,
        fields,
        workspaceId: 1,
        ...props,
      },
    })

  test('shows the create button only when rows can be created', async () => {
    const withButton = await mount({ canCreateRow: true })
    expect(withButton.find('.calendar-month-day__create').exists()).toBe(true)
    await withButton.find('.calendar-month-day__create').trigger('click')
    expect(withButton.emitted('create-row')[0]).toEqual(['2024-03-05'])
    const withoutButton = await mount({ canCreateRow: false })
    expect(withoutButton.find('.calendar-month-day__create').exists()).toBe(
      false
    )
  })

  test('shows a more link when there are hidden rows', async () => {
    const wrapper = await mount({
      stack: { count: 5, results: [card(1), card(2), card(3)] },
    })
    expect(wrapper.findAll('.calendar-card')).toHaveLength(3)
    expect(wrapper.find('.calendar-month-day__more').exists()).toBe(true)
    const few = await mount({
      stack: { count: 2, results: [card(1), card(2)] },
    })
    expect(few.find('.calendar-month-day__more').exists()).toBe(false)
  })

  test('marks the days outside of the month', async () => {
    const inside = await mount({ day: '2024-03-05', month: 2 })
    expect(inside.classes()).not.toContain('calendar-month-day--outside')
    const outside = await mount({ day: '2024-02-27', month: 2 })
    expect(outside.classes()).toContain('calendar-month-day--outside')
  })
})

describe('CalendarSharingIcalSlugSection', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  test('only renders when the ical feed is shared and shows the url', async () => {
    const hidden = await testApp.mount(CalendarSharingIcalSlugSection, {
      props: { view: { id: 1, ical_public: false } },
    })
    expect(hidden.find('.view-sharing__shared-link').exists()).toBe(false)
    const shown = await testApp.mount(CalendarSharingIcalSlugSection, {
      props: {
        view: {
          id: 1,
          ical_public: true,
          ical_feed_url:
            'http://localhost/api/database/views/calendar/slug.ics',
        },
      },
    })
    expect(shown.find('.view-sharing__shared-link-url').text()).toBe(
      'http://localhost/api/database/views/calendar/slug.ics'
    )
  })

  test('the rotate button is hidden when read only', async () => {
    const view = { id: 1, ical_public: true, ical_feed_url: 'http://x/y.ics' }
    const writable = await testApp.mount(CalendarSharingIcalSlugSection, {
      props: { view },
    })
    expect(writable.findAll('.view-sharing__shared-link-action')).toHaveLength(
      2
    )
    const readOnly = await testApp.mount(CalendarSharingIcalSlugSection, {
      props: { view, readOnly: true },
    })
    expect(readOnly.findAll('.view-sharing__shared-link-action')).toHaveLength(
      1
    )
  })
})

describe('TimelineGridRowFieldRules', () => {
  let testApp
  const Overlay = {
    name: 'Overlay',
    props: ['rows', 'rule', 'view', 'width', 'height', 'fields', 'storePrefix'],
    template: '<div class="overlay" :data-rule="rule.id"></div>',
  }

  class DependencyType extends TimelineFieldRuleType {
    static getType() {
      return 'known_rule'
    }

    getTimelineFieldRuleComponent() {
      return Overlay
    }
  }

  beforeEach(() => {
    testApp = new TestApp()
    testApp
      .getRegistry()
      .register('timelineFieldRules', new DependencyType({ app: testApp }))
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const mountWithRules = async (rules) => {
    for (const rule of rules) {
      testApp.getStore().commit('fieldRules/ADD_RULE', {
        tableId: 5,
        rule: { ...rule, table_id: 5 },
      })
    }
    return await testApp.mount(TimelineGridRowFieldRules, {
      props: {
        rows: [{ item: { id: 1 }, position: { top: 0 } }],
        fields,
        view: { id: 1, table_id: 5 },
        database: { id: 1 },
        width: 100,
        height: 100,
      },
    })
  }

  test('renders the registered component only for active, valid rules', async () => {
    const wrapper = await mountWithRules([
      { id: 1, type: 'known_rule', is_active: true, is_valid: true },
      { id: 2, type: 'known_rule', is_active: false, is_valid: true },
      { id: 3, type: 'known_rule', is_active: true, is_valid: false },
      { id: 4, type: 'unknown_rule', is_active: true, is_valid: true },
    ])
    await flushPromises()
    await nextTick()
    const overlays = wrapper.findAll('.overlay')
    expect(overlays).toHaveLength(1)
    expect(overlays[0].attributes('data-rule')).toBe('1')
  })
})

describe('TimelineDateSettingsForm', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  test('shows a warning without date fields', async () => {
    const wrapper = await testApp.mount(TimelineDateSettingsForm, {
      props: { fields, view: { start_date_field: null, end_date_field: null } },
    })
    expect(wrapper.find('.warning').exists()).toBe(true)
  })

  test('shows an error for incompatible fields and does not submit', async () => {
    const dateFields = [
      { id: 2, name: 'A', type: 'date', date_include_time: false },
      { id: 3, name: 'B', type: 'date', date_include_time: true },
    ]
    const wrapper = await testApp.mount(TimelineDateSettingsForm, {
      props: {
        fields: dateFields,
        view: { start_date_field: 2, end_date_field: 3 },
      },
    })
    expect(wrapper.find('.alert--error').exists()).toBe(true)
    await wrapper.find('form').trigger('submit')
    expect(wrapper.emitted('submit')).toBeUndefined()
  })

  test('submits compatible fields', async () => {
    const dateFields = [
      { id: 2, name: 'A', type: 'date', date_include_time: false },
      { id: 3, name: 'B', type: 'date', date_include_time: false },
    ]
    const wrapper = await testApp.mount(TimelineDateSettingsForm, {
      props: {
        fields: dateFields,
        view: { start_date_field: 2, end_date_field: 3 },
      },
    })
    await wrapper.find('form').trigger('submit')
    expect(wrapper.emitted('submit')[0]).toEqual([
      { start_date_field: 2, end_date_field: 3 },
    ])
  })
})
