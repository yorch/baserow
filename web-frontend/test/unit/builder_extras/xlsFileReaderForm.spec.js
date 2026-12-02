import { mountSuspended } from '@nuxt/test-utils/runtime'
import { enableAutoUnmount } from '@vue/test-utils'
import { describe, expect, test } from 'vitest'

import CoreXLSFileReaderServiceForm from '@baserow/modules/builder_extras/components/services/CoreXLSFileReaderServiceForm.vue'

enableAutoUnmount(afterEach)

describe('CoreXLSFileReaderServiceForm', () => {
  const mountForm = (props = {}) =>
    mountSuspended(CoreXLSFileReaderServiceForm, {
      props,
      global: { stubs: { InjectedFormulaInput: true } },
    })

  // Toggling the checkbox makes the form emit every one of its values.
  const valuesAfterToggle = async (wrapper) => {
    const input = wrapper.find('.checkbox__native')
    await input.setValue(!input.element.checked)
    const emitted = wrapper.emitted('values-changed')
    expect(emitted).toBeTruthy()
    return emitted.at(-1)[0]
  }

  test('starts with the default values', async () => {
    const wrapper = await mountForm()
    expect(wrapper.findAll('injected-formula-input-stub').length).toBe(2)
    expect(await valuesAfterToggle(wrapper)).toEqual({
      file: {},
      sheet_name: {},
      first_line_is_header: false,
    })
  })

  test('takes the stored values and ignores unknown keys', async () => {
    const wrapper = await mountForm({
      defaultValues: {
        file: { formula: "'a'" },
        first_line_is_header: false,
        other: 1,
      },
    })
    const values = await valuesAfterToggle(wrapper)
    expect(values.file).toEqual({ formula: "'a'" })
    expect(values.first_line_is_header).toBe(true)
    expect(values.other).toBeUndefined()
  })

  test('hidden fields are neither rendered nor kept', async () => {
    const wrapper = await mountForm({ hiddenFormFields: ['sheet_name'] })
    expect(wrapper.findAll('injected-formula-input-stub').length).toBe(1)
    expect((await valuesAfterToggle(wrapper)).sheet_name).toBeUndefined()
  })
})
