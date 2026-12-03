import { nextTick } from 'vue'

import GridViewFieldLongText from '@baserow/modules/database/components/view/grid/fields/GridViewFieldLongText'
import GridViewFieldRichText from '@baserow/modules/database/components/view/grid/fields/GridViewFieldRichText'
import RowEditFieldRichText from '@baserow/modules/database/components/row/RowEditFieldRichText'
import FunctionalGridViewFieldRichText from '@baserow/modules/database/components/view/grid/fields/FunctionalGridViewFieldRichText'
import GridViewFieldAI from '@baserow/modules/ai_field/components/GridViewFieldAI'
import FunctionalGridViewFieldAI from '@baserow/modules/ai_field/components/FunctionalGridViewFieldAI'
import RowEditFieldAI from '@baserow/modules/ai_field/components/RowEditFieldAI'
import { TestApp } from '@baserow/test/helpers/testApp'

function buildField(overrides = {}) {
  return {
    id: 1,
    type: 'ai',
    name: 'AI summary',
    ai_output_type: 'text',
    long_text_enable_rich_text: false,
    ai_generative_ai_type: null,
    ai_generative_ai_model: null,
    error: null,
    ...overrides,
  }
}

describe('AI field grid cells', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(() => {
    testApp.afterEach()
  })

  const mountCell = (Component, props = {}) =>
    testApp.mount(Component, {
      props: {
        field: buildField(),
        value: '',
        row: { id: 1 },
        readOnly: false,
        workspaceId: null,
        storePrefix: '',
        ...props,
      },
    })

  const generateButton = (wrapper) =>
    wrapper.find('.grid-view-field-ai__actions button')

  describe.each([
    ['GridViewFieldAI', GridViewFieldAI],
    ['FunctionalGridViewFieldAI', FunctionalGridViewFieldAI],
  ])('%s', (_name, Component) => {
    test('offers to generate the value of an empty cell', async () => {
      const wrapper = await mountCell(Component)

      expect(generateButton(wrapper).exists()).toBe(true)
      expect(generateButton(wrapper).attributes('disabled')).toBeUndefined()
    })

    test('does not offer to generate a value that is already there', async () => {
      const wrapper = await mountCell(Component, { value: 'Generated' })

      expect(generateButton(wrapper).exists()).toBe(false)
    })

    test('does not offer to generate when the grid is read only', async () => {
      const wrapper = await mountCell(Component, { readOnly: true })

      expect(generateButton(wrapper).exists()).toBe(false)
    })

    test('keeps the action visible but disabled when the field has an error', async () => {
      const wrapper = await mountCell(Component, {
        field: buildField({ error: 'The prompt is broken.' }),
      })

      expect(generateButton(wrapper).exists()).toBe(true)
      expect(generateButton(wrapper).attributes('disabled')).toBeDefined()
    })
  })

  test('renders generated markdown without mentions or images', async () => {
    const wrapper = await mountCell(GridViewFieldAI, {
      field: buildField({ long_text_enable_rich_text: true }),
      value: '**bold** and @9',
    })
    const output = wrapper.findComponent(GridViewFieldRichText)

    expect(output.exists()).toBe(true)
    expect(output.props('enableMentions')).toBe(false)
    expect(output.props('enableImages')).toBe(false)
  })

  test('renders the read only variant of generated markdown without mentions', async () => {
    const wrapper = await mountCell(FunctionalGridViewFieldAI, {
      field: buildField({ long_text_enable_rich_text: true }),
      value: '**bold** and @9',
    })
    const output = wrapper.findComponent(FunctionalGridViewFieldRichText)

    expect(output.exists()).toBe(true)
    expect(output.props('enableMentions')).toBe(false)
  })

  test('renders the value through the type of the output', async () => {
    const wrapper = await mountCell(GridViewFieldAI, {
      value: 'Generated text',
    })

    expect(wrapper.findComponent(GridViewFieldRichText).exists()).toBe(false)
    expect(wrapper.text()).toContain('Generated text')
  })

  test('keeps a generated plain text value read only', async () => {
    const wrapper = await mountCell(GridViewFieldAI, {
      value: 'Generated text',
    })

    expect(wrapper.findComponent(GridViewFieldLongText).props('readOnly')).toBe(
      true
    )
  })

  test('lets the rich text output be formatted', async () => {
    const wrapper = await mountCell(GridViewFieldAI, {
      field: buildField({ long_text_enable_rich_text: true }),
      value: 'Draft',
    })

    expect(wrapper.findComponent(GridViewFieldRichText).props('readOnly')).toBe(
      false
    )
  })

  test('offers to regenerate the value while the cell is being edited', async () => {
    const wrapper = await mountCell(GridViewFieldAI, {
      field: buildField({ long_text_enable_rich_text: true }),
      value: 'Draft',
    })

    expect(generateButton(wrapper).exists()).toBe(false)

    wrapper
      .findComponent(GridViewFieldRichText)
      .vm.$emit('editing-changed', true)
    await nextTick()

    expect(generateButton(wrapper).exists()).toBe(true)
    expect(generateButton(wrapper).text()).toContain('regenerate')
  })
})

describe('AI field row edit field', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(() => {
    testApp.afterEach()
  })

  test('renders generated markdown without mentions or images', async () => {
    const wrapper = await testApp.mount(RowEditFieldAI, {
      props: {
        field: buildField({ long_text_enable_rich_text: true }),
        value: '**bold** and @9',
        row: { id: 1 },
        readOnly: false,
        workspaceId: null,
      },
    })
    const output = wrapper.findComponent(RowEditFieldRichText)

    expect(output.exists()).toBe(true)
    expect(output.props('enableMentions')).toBe(false)
    expect(output.props('enableImages')).toBe(false)
  })
})
