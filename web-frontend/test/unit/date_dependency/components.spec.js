import { flushPromises } from '@vue/test-utils'
import { TestApp } from '@baserow/test/helpers/testApp'
import DateDependencyConnection from '@baserow/modules/date_dependency/components/DateDependencyConnection'
import DateDependencyFieldContextItem from '@baserow/modules/date_dependency/components/DateDependencyFieldContextItem'
import DateDependencyFieldTypeIcon from '@baserow/modules/date_dependency/components/DateDependencyFieldTypeIcon'
import DateDependencyModal from '@baserow/modules/date_dependency/components/DateDependencyModal'
import { DateDependencyPlugin } from '@baserow/modules/date_dependency/plugins'

const TABLE_ID = 5
const DAY = 86400

const fields = [
  { id: 1, name: 'Name', type: 'text', primary: true },
  { id: 2, name: 'Start', type: 'date', date_include_time: false },
  { id: 3, name: 'End', type: 'date', date_include_time: false },
  { id: 4, name: 'Start time', type: 'date', date_include_time: true },
  { id: 5, name: 'Duration', type: 'duration', duration_format: 'd h' },
  { id: 6, name: 'Duration 2', type: 'duration', duration_format: 'h:mm' },
  {
    id: 7,
    name: 'Parents',
    type: 'link_row',
    link_row_table_id: TABLE_ID,
  },
  { id: 8, name: 'Other', type: 'link_row', link_row_table_id: 99 },
]

const rule = {
  id: 1,
  table_id: TABLE_ID,
  type: 'date_dependency',
  is_active: true,
  is_valid: true,
  error_text: null,
  start_date_field_id: 2,
  end_date_field_id: 3,
  duration_field_id: 5,
  dependency_linkrow_field_id: 7,
}

const table = { id: TABLE_ID, name: 'Projects', database_id: 1 }
const database = { id: 1, workspace: { id: 1 } }

describe('date dependency registration', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  test('registers the plugin, the field context item and the timeline rule', () => {
    const registry = testApp.getRegistry()
    expect(registry.exists('plugin', 'date_dependency')).toBe(true)
    expect(registry.exists('fieldContextItem', 'date_dependency')).toBe(true)
    expect(registry.exists('timelineFieldRules', 'date_dependency')).toBe(true)
  })

  test('the timeline overlay needs a link row field', () => {
    const type = testApp
      .getRegistry()
      .get('timelineFieldRules', 'date_dependency')
    const view = { id: 1, table_id: TABLE_ID }
    expect(type.getTimelineFieldRuleComponent(rule, view, database)).toBe(
      DateDependencyConnection
    )
    expect(
      type.getTimelineFieldRuleComponent(
        { ...rule, dependency_linkrow_field_id: null },
        view,
        database
      )
    ).toBeNull()
  })

  test('the plugin extends the menus and the grid header', () => {
    const plugin = new DateDependencyPlugin({ app: testApp })
    expect(
      plugin.getAdditionalApplicationChildContextComponents(
        {},
        { type: 'database' },
        table
      )
    ).toHaveLength(1)
    expect(
      plugin.getAdditionalViewContextComponents({}, table, { id: 1 })
    ).toHaveLength(1)
    expect(plugin.getGridViewFieldTypeIconsBefore({}, {}, {})).toEqual([
      DateDependencyFieldTypeIcon,
    ])
  })
})

describe('DateDependencyFieldContextItem', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const mount = (field) =>
    testApp.mount(DateDependencyFieldContextItem, {
      props: { field, table, database },
    })

  test('is shown for the fields the rule can use', async () => {
    for (const id of [2, 3, 5, 7]) {
      const wrapper = await mount(fields.find((f) => f.id === id))
      expect(wrapper.text()).toContain(
        'dateDependencyModal.contextMenuItemLabel'
      )
    }
  })

  test('is hidden for the other fields', async () => {
    for (const id of [1, 4, 6, 8]) {
      const wrapper = await mount(fields.find((f) => f.id === id))
      expect(wrapper.text()).toBe('')
    }
  })
})

describe('DateDependencyFieldTypeIcon', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const mount = (field) =>
    testApp.mount(DateDependencyFieldTypeIcon, {
      props: { field, table, database, view: { id: 1 } },
    })

  test('is only shown for the fields of an active rule', async () => {
    testApp.getStore().commit('fieldRules/CLEAR_RULES', { tableId: TABLE_ID })
    testApp.getStore().commit('fieldRules/ADD_RULE', {
      tableId: TABLE_ID,
      rule,
    })
    expect(
      (await mount(fields[1])).find('.date-dependency-field-icon').exists()
    ).toBe(true)
    expect(
      (await mount(fields[0])).find('.date-dependency-field-icon').exists()
    ).toBe(false)
  })

  test('is red when the rule is invalid', async () => {
    testApp.getStore().commit('fieldRules/CLEAR_RULES', { tableId: TABLE_ID })
    testApp.getStore().commit('fieldRules/ADD_RULE', {
      tableId: TABLE_ID,
      rule: { ...rule, is_valid: false, error_text: 'Broken' },
    })
    const wrapper = await mount(fields[1])
    expect(
      wrapper
        .find('.date-dependency-field-icon__link')
        .classes('date-dependency-field-icon__link--error')
    ).toBe(true)
  })

  test('is hidden when the rule is disabled', async () => {
    testApp.getStore().commit('fieldRules/CLEAR_RULES', { tableId: TABLE_ID })
    testApp.getStore().commit('fieldRules/ADD_RULE', {
      tableId: TABLE_ID,
      rule: { ...rule, is_active: false },
    })
    expect(
      (await mount(fields[1])).find('.date-dependency-field-icon').exists()
    ).toBe(false)
  })
})

describe('DateDependencyModal', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
    testApp.mock.onGet(`/database/fields/table/${TABLE_ID}/`).reply(200, fields)
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const open = async (existingRule = null) => {
    testApp.getStore().commit('fieldRules/CLEAR_RULES', { tableId: TABLE_ID })
    if (existingRule) {
      testApp.getStore().commit('fieldRules/ADD_RULE', {
        tableId: TABLE_ID,
        rule: existingRule,
      })
    }
    const wrapper = await testApp.mount(DateDependencyModal, {
      props: { table, database },
    })
    wrapper.vm.show()
    await flushPromises()
    return wrapper
  }

  test('only offers compatible fields', async () => {
    const wrapper = await open()
    const dropdowns = wrapper.findAllComponents({ name: 'Dropdown' })
    expect(dropdowns).toHaveLength(4)
    const names = (index) =>
      dropdowns[index]
        .findAllComponents({ name: 'DropdownItem' })
        .map((item) => item.props('name'))
    // start and end: dates without time
    expect(names(0)).toEqual(['Start', 'End'])
    expect(names(1)).toEqual(['Start', 'End'])
    // duration: "d h" only
    expect(names(2)).toEqual(['Duration'])
    // link row: self referencing only
    expect(names(3)).toEqual(['Parents'])
  })

  test('creates a rule', async () => {
    const wrapper = await open()
    testApp.mock.onPost(`/database/field-rules/${TABLE_ID}/`).reply(200, rule)
    const dropdowns = wrapper.findAllComponents({ name: 'Dropdown' })
    // Select the values in the order of the form.
    for (const [index, value] of [
      [0, 2],
      [1, 3],
      [2, 5],
      [3, 7],
    ]) {
      wrapper.findAllComponents({ name: 'Dropdown' })[index].vm.select(value)
      await flushPromises()
    }
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    const request = testApp.mock.history.post.find((r) =>
      r.url.includes('field-rules')
    )
    expect(JSON.parse(request.data)).toEqual({
      type: 'date_dependency',
      is_active: true,
      start_date_field_id: 2,
      end_date_field_id: 3,
      duration_field_id: 5,
      dependency_linkrow_field_id: 7,
    })
    expect(
      testApp.getStore().getters['fieldRules/getRulesByType']({
        tableId: TABLE_ID,
        ruleType: 'date_dependency',
      })
    ).toHaveLength(1)
  })

  test('disables an existing rule', async () => {
    const wrapper = await open(rule)
    testApp.mock
      .onPut(`/database/field-rules/${TABLE_ID}/rule/1/`)
      .reply(200, { ...rule, is_active: false })
    const switchInput = wrapper.findComponent({ name: 'SwitchInput' })
    expect(switchInput.exists()).toBe(true)
    await switchInput.vm.$emit('update:modelValue', false)
    await flushPromises()
    // the pickers are hidden when the rule is disabled
    expect(wrapper.findAllComponents({ name: 'Dropdown' })).toHaveLength(0)
    await wrapper.find('form').trigger('submit')
    await flushPromises()
    const request = testApp.mock.history.put[0]
    expect(JSON.parse(request.data)).toEqual({
      type: 'date_dependency',
      is_active: false,
    })
  })

  test('creates a compatible field with the next available name', async () => {
    const wrapper = await open()
    testApp.mock.onPost(`/database/fields/table/${TABLE_ID}/`).reply(200, {
      id: 20,
      name: 'dateDependencyModal.durationFieldLabel',
      type: 'duration',
    })
    await wrapper
      .findAll('.date-dependency-modal__add-field')[2]
      .trigger('click')
    await flushPromises()
    const request = testApp.mock.history.post[0]
    expect(JSON.parse(request.data)).toEqual({
      name: 'dateDependencyModal.durationFieldLabel',
      type: 'duration',
      duration_format: 'd h',
    })
  })
})

describe('DateDependencyConnection', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  const row = (id, start, end, days, parents = []) => ({
    id,
    field_1: `Row ${id}`,
    field_2: start,
    field_3: end,
    field_5: days * DAY,
    field_7: parents.map((p) => ({ id: p, value: `Row ${p}` })),
  })
  const entries = [
    {
      item: row(1, '2026-03-01', '2026-03-03', 3),
      position: { top: 0 },
    },
    {
      item: row(2, '2026-03-04', '2026-03-05', 2, [1]),
      position: { top: 33 },
    },
    {
      item: row(3, '2026-03-04', '2026-03-05', 2, [2]),
      position: { top: 66 },
    },
  ]

  // Each day is 20px wide.
  const getRowPosition = ({ item, position }) => {
    const left = (parseInt(item.field_2.slice(-2)) - 1) * 20
    const days = item.field_5 / DAY
    return { left, width: days * 20, top: position.top, height: 33 }
  }

  const mount = (rows = entries) =>
    testApp.mount(DateDependencyConnection, {
      props: {
        rows,
        fields,
        rule,
        view: { id: 1, table_id: TABLE_ID },
        width: 600,
        height: 100,
        storePrefix: 'page/',
      },
      global: { provide: { getRowPosition } },
    })

  test('draws a connection per predecessor', async () => {
    const wrapper = await mount()
    expect(wrapper.findAll('.date-dependency-connection__item')).toHaveLength(2)
    expect(wrapper.findAll('.date-dependency-connection__arrow')).toHaveLength(
      2
    )
    // row 3 starts together with row 2, which is invalid
    const items = wrapper.findAll('.date-dependency-connection__item')
    expect(items[0].classes()).not.toContain(
      'date-dependency-connection__item--error'
    )
    expect(items[1].classes()).toContain(
      'date-dependency-connection__item--error'
    )
    expect(items[1].find('title').text()).toBe(
      'dateDependency.predecessorEndAfterSuccessorStart'
    )
  })

  test('skips connections of rows that are not visible', async () => {
    const wrapper = await mount([entries[1]])
    expect(wrapper.findAll('.date-dependency-connection__item')).toHaveLength(0)
  })

  test('removes a connection when it is clicked', async () => {
    const wrapper = await mount()
    const dispatch = vi
      .spyOn(testApp.getStore(), 'dispatch')
      .mockResolvedValue(undefined)
    await wrapper.find('.date-dependency-connection__hit').trigger('click')
    const call = dispatch.mock.calls.find(
      ([name]) => name === 'page/view/timeline/updateRowValue'
    )
    expect(call).toBeTruthy()
    expect(call[1].row.id).toBe(2)
    expect(call[1].value).toEqual([])
    expect(call[1].field.id).toBe(7)
  })

  test('has a handle per visible row', async () => {
    const wrapper = await mount()
    expect(wrapper.findAll('.date-dependency-connection__handle')).toHaveLength(
      3
    )
  })
})
