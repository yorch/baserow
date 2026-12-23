import { vi } from 'vitest'

import GridViewFieldAI from '@baserow/modules/ai_field/components/GridViewFieldAI'
import RowEditFieldAI from '@baserow/modules/ai_field/components/RowEditFieldAI'
import GenerateAIValuesContextItem from '@baserow/modules/ai_field/components/GenerateAIValuesContextItem'
import GenerateAIValuesSelectionItem from '@baserow/modules/ai_field/components/GenerateAIValuesSelectionItem'
import { canGenerateAIFieldValues } from '@baserow/modules/ai_field/utils/aiField'
import { TestApp } from '@baserow/test/helpers/testApp'

function buildField(overrides = {}) {
  return {
    id: 1,
    type: 'ai',
    name: 'AI summary',
    table_id: 10,
    ai_output_type: 'text',
    long_text_enable_rich_text: false,
    ai_generative_ai_type: null,
    ai_generative_ai_model: null,
    error: null,
    ...overrides,
  }
}

function buildTable() {
  return { id: 10 }
}

function buildDatabase() {
  return { workspace: { id: 5 } }
}

describe('canGenerateAIFieldValues', () => {
  const registry = {
    get: () => ({ canWriteFieldValues: (field) => field.writable }),
  }

  test('requires the table row update permission and the field write permission', () => {
    const table = buildTable()
    const hasPermission = vi.fn(() => true)
    const field = { type: 'ai', writable: true }

    expect(
      canGenerateAIFieldValues(
        { $hasPermission: hasPermission, $registry: registry },
        field,
        table,
        5
      )
    ).toBe(true)
    expect(hasPermission).toHaveBeenCalledWith(
      'database.table.update_row',
      table,
      5
    )
    expect(
      canGenerateAIFieldValues(
        {
          $hasPermission: () => false,
          $registry: registry,
        },
        field,
        table,
        5
      )
    ).toBe(false)
    expect(
      canGenerateAIFieldValues(
        { $hasPermission: () => true, $registry: registry },
        { type: 'ai', writable: false },
        table,
        5
      )
    ).toBe(false)
  })
})

describe('AI field generation permission gating', () => {
  let testApp

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(() => {
    testApp.afterEach()
  })

  function denyFieldWrite() {
    const fieldType = testApp.getRegistry().get('field', 'ai')
    return vi.spyOn(fieldType, 'canWriteFieldValues').mockReturnValue(false)
  }

  test('grid cell hides the generate action without the field write permission', async () => {
    const spy = denyFieldWrite()
    try {
      const wrapper = await testApp.mount(GridViewFieldAI, {
        props: {
          field: buildField(),
          value: '',
          row: { id: 1 },
          readOnly: false,
          workspaceId: 5,
        },
      })

      expect(wrapper.find('.grid-view-field-ai__actions').exists()).toBe(false)
    } finally {
      spy.mockRestore()
    }
  })

  test('row edit hides the generate action without the field write permission', async () => {
    const spy = denyFieldWrite()
    try {
      const wrapper = await testApp.mount(RowEditFieldAI, {
        props: {
          field: buildField(),
          value: '',
          row: { id: 1 },
          readOnly: false,
          workspaceId: 5,
        },
      })

      expect(wrapper.find('.row-edit-field-ai__actions').exists()).toBe(false)
    } finally {
      spy.mockRestore()
    }
  })

  test('field context item is hidden without the field write permission', async () => {
    const spy = denyFieldWrite()
    try {
      const wrapper = await testApp.mount(GenerateAIValuesContextItem, {
        props: {
          field: buildField(),
          table: buildTable(),
          database: buildDatabase(),
        },
      })

      expect(wrapper.find('.context__menu-item-link').exists()).toBe(false)
    } finally {
      spy.mockRestore()
    }
  })

  test('selection context item is hidden without the field write permission', async () => {
    const spy = denyFieldWrite()
    try {
      const wrapper = await testApp.mount(GenerateAIValuesSelectionItem, {
        props: {
          field: buildField(),
          getRows: async () => [],
          table: buildTable(),
          database: buildDatabase(),
        },
      })

      expect(wrapper.find('.context__menu-item-link').exists()).toBe(false)
    } finally {
      spy.mockRestore()
    }
  })
})
