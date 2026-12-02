import { TestApp } from '@baserow/test/helpers/testApp'
import {
  NULL_STACK_ID,
  findInsertIndex,
  getStackIdOfRow,
} from '@baserow/modules/extra_views/store/kanban'

const STORE = 'page/view/kanban'

const option = (id) => ({ id, value: `Option ${id}`, color: 'blue' })

const fields = [
  { id: 1, name: 'Name', type: 'text', primary: true },
  {
    id: 2,
    name: 'Status',
    type: 'single_select',
    select_options: [option(10), option(11)],
  },
]

const row = (id, optionId = null, order = null) => ({
  id,
  order: `${order || id}.00000000000000000000`,
  field_1: `Row ${id}`,
  field_2: optionId === null ? null : option(optionId),
})

const view = {
  id: 1,
  type: 'kanban',
  table_id: 1,
  name: 'Kanban',
  order: 1,
  filter_type: 'AND',
  filters: [],
  filter_groups: [],
  filters_disabled: false,
  sortings: [],
  group_bys: [],
  decorations: [],
  public: false,
  single_select_field: 2,
  card_cover_image_field: null,
}

describe('kanban helpers', () => {
  test('getStackIdOfRow', () => {
    expect(getStackIdOfRow(row(1, 10), 2)).toBe('10')
    expect(getStackIdOfRow(row(1), 2)).toBe(NULL_STACK_ID)
  })

  test('findInsertIndex orders by the row order, then id', () => {
    const results = [row(1), row(2), row(4)]
    expect(findInsertIndex(results, row(3))).toBe(2)
    expect(findInsertIndex(results, row(5))).toBe(3)
    expect(findInsertIndex(results, row(0, null, 0.5))).toBe(0)
  })
})

describe('kanban store', () => {
  let testApp = null
  let store = null

  beforeEach(async () => {
    testApp = new TestApp()
    store = testApp.getStore()
    await store.dispatch('view/forceCreate', { data: { ...view } })
    testApp.mock.onGet('/database/views/kanban/1/').reply(200, {
      rows: {
        null: { count: 1, results: [row(1)] },
        10: { count: 3, results: [row(2, 10), row(3, 10)] },
        11: { count: 0, results: [] },
      },
    })
    await store.dispatch(`${STORE}/fetchInitial`, {
      kanbanId: 1,
      singleSelectFieldId: 2,
      adhocFiltering: false,
      adhocSorting: false,
    })
  })

  afterEach(() => {
    testApp.afterEach()
  })

  const stack = (id) => store.getters[`${STORE}/getStack`](id)
  const selected = () => store.getters['view/get'](1)

  test('fetchInitial stores a stack per select option', () => {
    expect(stack(NULL_STACK_ID).count).toBe(1)
    expect(stack('10').count).toBe(3)
    expect(stack('10').results.map((r) => r.id)).toEqual([2, 3])
    expect(stack('11').results).toEqual([])
  })

  test('createdNewRow inserts the row in the stack of its option', async () => {
    await store.dispatch(`${STORE}/createdNewRow`, {
      view: selected(),
      fields,
      values: row(4, 11),
    })
    expect(stack('11').results.map((r) => r.id)).toEqual([4])
    expect(stack('11').count).toBe(1)
    // Creating a row again is idempotent.
    await store.dispatch(`${STORE}/createdNewRow`, {
      view: selected(),
      fields,
      values: row(4, 11),
    })
    expect(stack('11').count).toBe(1)
  })

  test('updatedExistingRow moves the card to the new stack', async () => {
    await store.dispatch(`${STORE}/updatedExistingRow`, {
      view: selected(),
      fields,
      row: { id: 2 },
      values: { field_2: option(11) },
    })
    expect(stack('10').results.map((r) => r.id)).toEqual([3])
    expect(stack('10').count).toBe(2)
    expect(stack('11').results.map((r) => r.id)).toEqual([2])
    expect(stack('11').count).toBe(1)
  })

  test('updatedExistingRow ignores rows that are not loaded', async () => {
    await store.dispatch(`${STORE}/updatedExistingRow`, {
      view: selected(),
      fields,
      row: { id: 999 },
      values: { field_2: option(11) },
    })
    expect(stack('11').count).toBe(0)
  })

  test('deletedExistingRow removes the card and decreases the count', async () => {
    await store.dispatch(`${STORE}/deletedExistingRow`, {
      view: selected(),
      fields,
      row: row(3, 10),
    })
    expect(stack('10').results.map((r) => r.id)).toEqual([2])
    expect(stack('10').count).toBe(2)
  })

  test('deleting a row that was not loaded still decreases the count', async () => {
    await store.dispatch(`${STORE}/deletedExistingRow`, {
      view: selected(),
      fields,
      row: row(50, 10),
    })
    expect(stack('10').count).toBe(2)
    expect(stack('10').results).toHaveLength(2)
  })

  test('dragging a card moves it between the stacks locally', async () => {
    const dragged = stack('10').results[0]
    await store.dispatch(`${STORE}/startRowDrag`, { row: dragged })
    expect(store.getters[`${STORE}/getDraggingRow`].id).toBe(2)
    await store.dispatch(`${STORE}/forceMoveRowTo`, {
      row: dragged,
      targetStackId: '11',
    })
    expect(stack('11').results.map((r) => r.id)).toEqual([2])
    expect(stack('10').count).toBe(2)
    await store.dispatch(`${STORE}/forceMoveRowBefore`, {
      row: dragged,
      targetRow: stack('10').results[0],
      targetStackId: '10',
    })
    expect(stack('10').results.map((r) => r.id)).toEqual([2, 3])
    expect(stack('11').count).toBe(0)
  })
})
