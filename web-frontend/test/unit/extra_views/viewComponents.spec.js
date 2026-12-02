import { TestApp } from '@baserow/test/helpers/testApp'
import KanbanViewStack from '@baserow/modules/extra_views/components/kanban/KanbanViewStack'
import TimelineGrid from '@baserow/modules/extra_views/components/timeline/TimelineGrid'
import TimelineGridRow from '@baserow/modules/extra_views/components/timeline/TimelineGridRow'
import moment from '@baserow/modules/core/moment'
import { getTimelineRange } from '@baserow/modules/extra_views/utils/timeline'

const fields = [{ id: 1, name: 'Name', type: 'text', primary: true }]
const startField = { id: 2, type: 'date', date_include_time: false }
const endField = { id: 3, type: 'date', date_include_time: false }

describe('view components', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  test('a kanban stack shows its cards and emits when a card is pressed', async () => {
    const results = [1, 2].map((id) => ({
      id,
      field_1: `Row ${id}`,
      _: { metadata: {} },
    }))
    const wrapper = await testApp.mount(KanbanViewStack, {
      props: {
        option: { id: 10, value: 'Todo', color: 'blue' },
        stackId: '10',
        stack: { count: 7, results, loading: false },
        cardFields: fields,
        workspaceId: 1,
      },
    })
    expect(wrapper.find('.kanban-view-stack__title').text()).toBe('Todo')
    expect(wrapper.find('.kanban-view-stack__count').text()).toBe('7')
    const cards = wrapper.findAll('.kanban-view-stack__card')
    expect(cards).toHaveLength(2)
    await cards[1].trigger('mousedown')
    expect(wrapper.emitted('card-down')[0][1].id).toBe(2)
  })

  test('the empty kanban stack is called uncategorized', async () => {
    const wrapper = await testApp.mount(KanbanViewStack, {
      props: {
        stackId: 'null',
        stack: { count: 0, results: [] },
        cardFields: fields,
        workspaceId: 1,
      },
    })
    expect(wrapper.find('.kanban-view-stack__title').text()).toBe(
      'kanbanViewStack.uncategorized'
    )
  })

  describe('timeline', () => {
    const range = getTimelineRange('2024-03-15', 'month')
    const row = (id, start, end) => ({
      id,
      field_1: `Row ${id}`,
      field_2: start,
      field_3: end,
    })

    test('a row bar emits the moved steps', async () => {
      const wrapper = await testApp.mount(TimelineGridRow, {
        props: {
          row: row(1, '2024-03-02', '2024-03-03'),
          top: 0,
          height: 33,
          label: 'Row 1',
          startField,
          endField,
          range,
          width: 310,
          timescale: 'month',
        },
      })
      const bar = wrapper.find('.timeline-grid-row__bar')
      expect(bar.attributes('style')).toContain('left: 10px')
      expect(bar.attributes('style')).toContain('width: 20px')
      await bar.trigger('mousedown', { button: 0, clientX: 100 })
      document.dispatchEvent(new MouseEvent('mousemove', { clientX: 125 }))
      document.dispatchEvent(new MouseEvent('mouseup', { clientX: 125 }))
      expect(wrapper.emitted('change')[0][0]).toMatchObject({
        mode: 'move',
        steps: 3,
        unit: 'day',
      })
    })

    test('a click without moving opens the row', async () => {
      const wrapper = await testApp.mount(TimelineGridRow, {
        props: {
          row: row(1, '2024-03-02', '2024-03-03'),
          top: 0,
          height: 33,
          startField,
          endField,
          range,
          width: 310,
          timescale: 'month',
        },
      })
      await wrapper
        .find('.timeline-grid-row__bar')
        .trigger('mousedown', { button: 0, clientX: 100 })
      document.dispatchEvent(new MouseEvent('mouseup', { clientX: 100 }))
      expect(wrapper.emitted('open')[0][0].id).toBe(1)
      expect(wrapper.emitted('change')).toBeUndefined()
    })

    test('the grid renders a bar per row and hides rows without dates', async () => {
      const wrapper = await testApp.mount(TimelineGrid, {
        props: {
          rows: [
            row(1, '2024-03-02', '2024-03-03'),
            row(2, null, null),
            row(3, '2024-05-02', '2024-05-03'),
          ],
          fields,
          view: { id: 1, table_id: 1 },
          database: { id: 1 },
          startField,
          endField,
          range: getTimelineRange(
            moment.utc('2024-03-15').toISOString(),
            'month'
          ),
          timescale: 'month',
        },
      })
      expect(wrapper.findAll('.timeline-grid__label')).toHaveLength(3)
      // Only the first row is inside the visible month.
      expect(wrapper.findAll('.timeline-grid-row__bar')).toHaveLength(1)
      expect(wrapper.findAll('.timeline-grid__column')).toHaveLength(31)
    })
  })
})
