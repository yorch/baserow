import { vi } from 'vitest'
import { AIFieldType } from '@baserow/modules/ai_field/fieldTypes'
import {
  AIFieldTextOutputType,
  AIFieldChoiceOutputType,
} from '@baserow/modules/ai_field/outputTypes'
import { GenerateAIValuesJobType } from '@baserow/modules/ai_field/jobTypes'
import { AIFieldsAIProviderModelFeatureType } from '@baserow/modules/ai_field/aiProviderModelFeatureTypes'
import { extendFormulaFieldType } from '@baserow/modules/ai_field/formulaExtension'
import AIFieldService from '@baserow/modules/ai_field/services/aiField'
import FieldAISubForm from '@baserow/modules/ai_field/components/FieldAISubForm'
import { TestApp } from '@baserow/test/helpers/testApp'

function buildApp() {
  const store = { dispatch: vi.fn() }
  const textFieldType = {
    toHumanReadableString: vi.fn(() => 'text'),
    getSort: vi.fn(() => 'text-sort'),
  }
  const selectFieldType = {
    toHumanReadableString: vi.fn(() => 'select'),
    getSort: vi.fn(() => 'select-sort'),
  }
  const fieldTypes = {
    long_text: textFieldType,
    single_select: selectFieldType,
  }
  const app = { $store: store, $i18n: { t: (key) => key } }
  const context = { app }
  const outputTypes = {
    text: new AIFieldTextOutputType(context),
    choice: new AIFieldChoiceOutputType(context),
  }
  app.$registry = {
    exists: (namespace, type) =>
      namespace === 'aiFieldOutputType' && type in outputTypes,
    get: (namespace, type) =>
      namespace === 'aiFieldOutputType' ? outputTypes[type] : fieldTypes[type],
  }
  return { app, context, store, textFieldType, selectFieldType }
}

describe('AIFieldType', () => {
  test('answers for the values like the type of the output', () => {
    const { context, textFieldType, selectFieldType } = buildApp()
    const type = new AIFieldType(context)

    const textField = { type: 'ai', ai_output_type: 'text' }
    const choiceField = { type: 'ai', ai_output_type: 'choice' }

    expect(type.toHumanReadableString(textField, 'a')).toBe('text')
    expect(textFieldType.toHumanReadableString).toHaveBeenCalledWith(
      textField,
      'a'
    )
    expect(type.toHumanReadableString(choiceField, { value: 'a' })).toBe(
      'select'
    )
    expect(selectFieldType.toHumanReadableString).toHaveBeenCalled()
  })

  test('finds the field among the arguments that have none first', () => {
    const { context, selectFieldType } = buildApp()
    const type = new AIFieldType(context)

    expect(type.getSort('field_1', 'ASC', { ai_output_type: 'choice' })).toBe(
      'select-sort'
    )
    expect(selectFieldType.getSort).toHaveBeenCalled()
  })

  test('falls back to the text output without a known output type', () => {
    const { context } = buildApp()
    const type = new AIFieldType(context)

    expect(type.getOutputTypeName({})).toBe('text')
    expect(type.getOutputFieldType({ ai_output_type: 'unknown' })).toBeDefined()
    expect(type.getType()).toBe('ai')
  })

  test('is not offered as primary field and has no default value', () => {
    const { context } = buildApp()
    const type = new AIFieldType(context)
    expect(type.canBePrimaryField).toBe(false)
    expect(type.canBeDefaultValue()).toBe(false)
  })

  test('exposes the error of the backend', () => {
    const { context } = buildApp()
    const type = new AIFieldType(context)
    expect(type.getError({ error: 'broken' })).toBe('broken')
    expect(type.getError({})).toBeNull()
  })
})

describe('output types', () => {
  test('map to the field types that store the values', () => {
    const { context } = buildApp()
    expect(new AIFieldTextOutputType(context).getBaserowFieldType()).toBe(
      'long_text'
    )
    const choice = new AIFieldChoiceOutputType(context)
    expect(choice.getBaserowFieldType()).toBe('single_select')
    expect(choice.hasSelectOptions()).toBe(true)
    expect(choice.hasRichText()).toBe(false)
    expect(new AIFieldTextOutputType(context).hasRichText()).toBe(true)
  })
})

describe('GenerateAIValuesJobType', () => {
  test('tells the user about a failure', async () => {
    const { context, store } = buildApp()
    const type = new GenerateAIValuesJobType(context)
    await type.onJobFailed({ human_readable_error: 'No credit' })
    expect(store.dispatch).toHaveBeenCalledWith('toast/error', {
      title: 'generateAIValuesJobType.failedTitle',
      message: 'No credit',
    })
  })

  test('does not bother the user about a failed automatic update', async () => {
    const { context, store } = buildApp()
    const type = new GenerateAIValuesJobType(context)
    await type.onJobFailed({ is_auto_update: true })
    expect(store.dispatch).not.toHaveBeenCalled()
    expect(GenerateAIValuesJobType.getType()).toBe('generate_ai_values')
  })
})

test('the AI provider feature uses the identifier of the backend', () => {
  expect(AIFieldsAIProviderModelFeatureType.getType()).toBe('ai_fields')
})

describe('extendFormulaFieldType', () => {
  test('adds the component below the formula input', () => {
    const formulaType = { getAdditionalFormInputComponents: () => ['other'] }
    extendFormulaFieldType({ get: () => formulaType })
    const components = formulaType.getAdditionalFormInputComponents()
    expect(components).toHaveLength(2)
    expect(components[0]).toBe('other')
  })
})

describe('AIFieldService', () => {
  test('builds the requests', async () => {
    const client = { post: vi.fn() }
    const service = AIFieldService(client)

    service.generateValues(5, [1, 2])
    expect(client.post).toHaveBeenLastCalledWith(
      '/database/fields/5/generate-ai-field-values/',
      { row_ids: [1, 2] }
    )

    service.generateValuesForView(5, { viewId: 3, onlyEmpty: true })
    expect(client.post).toHaveBeenLastCalledWith('/jobs/', {
      type: 'generate_ai_values',
      field_id: 5,
      view_id: 3,
      only_empty: true,
    })

    service.generateValuesForView(5)
    expect(client.post).toHaveBeenLastCalledWith('/jobs/', {
      type: 'generate_ai_values',
      field_id: 5,
    })

    service.generateFormula(9, {
      aiType: 'openai',
      aiModel: 'gpt',
      aiTemperature: null,
      aiPrompt: 'join',
    })
    expect(client.post).toHaveBeenLastCalledWith(
      '/database/fields/table/9/generate-ai-formula/',
      { ai_type: 'openai', ai_model: 'gpt', ai_prompt: 'join' }
    )
  })
})

describe('FieldAISubForm output type', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(() => {
    testApp.afterEach()
  })

  const mountForm = () =>
    testApp.mount(FieldAISubForm, {
      props: {
        table: { id: 1 },
        database: { workspace: { id: 1 } },
        view: {},
        allFieldsInTable: [],
        defaultValues: { type: 'ai' },
        primary: false,
      },
    })

  const outputTypeControl = (wrapper) =>
    wrapper
      .findAll('.control')
      .find((control) =>
        control.text().includes('fieldAISubForm.outputTypeLabel')
      )

  test('shows the output type the form starts on', async () => {
    const control = outputTypeControl(await mountForm())

    expect(control.find('.dropdown__selected').text()).toBe(
      'aiFieldOutputType.text'
    )
  })

  test('starts new AI text fields with rich text formatting enabled', async () => {
    const wrapper = await mountForm()
    const richText = wrapper
      .findAll('.checkbox')
      .find((checkbox) =>
        checkbox.text().includes('fieldAISubForm.enableRichText')
      )

    expect(richText.find('input').element.checked).toBe(true)
  })

  test('still shows an output type when the value is missing', async () => {
    const wrapper = await mountForm()
    wrapper.vm.values.ai_output_type = undefined
    await wrapper.vm.$nextTick()

    expect(outputTypeControl(wrapper).find('.dropdown__selected').text()).toBe(
      'aiFieldOutputType.text'
    )
  })
})
