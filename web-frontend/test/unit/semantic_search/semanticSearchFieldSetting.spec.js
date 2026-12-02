import { h } from 'vue'
import { useNuxtApp } from '#app'
import { mountSuspended } from '@nuxt/test-utils/runtime'
import flushPromises from 'flush-promises'

import form from '@baserow/modules/core/mixins/form'
import SemanticSearchFieldSetting from '@baserow/modules/semantic_search/components/SemanticSearchFieldSetting'

// A field form that has the setting as its child, like the real field form.
const FieldFormStub = {
  name: 'FieldFormStub',
  mixins: [form],
  props: {
    fieldValues: { type: Object, required: true },
    fieldDefaults: { type: Object, default: () => ({}) },
  },
  render() {
    return h(SemanticSearchFieldSetting, {
      fieldValues: this.fieldValues,
      defaultValues: this.fieldDefaults,
    })
  },
}

describe('SemanticSearchFieldSetting', () => {
  let store = null

  beforeEach(() => {
    store = useNuxtApp().$store
    setAvailable(true)
  })

  afterEach(() => {
    store.commit('settings/SET_SETTINGS', {})
  })

  function setAvailable(available) {
    store.commit('settings/SET_SETTINGS', {
      semantic_search: { available, max_results: 100 },
    })
  }

  async function mountSetting({ type = 'text', ...rest } = {}, defaults = {}) {
    const wrapper = await mountSuspended(FieldFormStub, {
      props: {
        fieldValues: { type, ...rest },
        fieldDefaults: defaults,
      },
    })
    await flushPromises()
    return wrapper
  }

  const isDisabled = (wrapper) =>
    wrapper.find('.switch').classes().includes('switch--disabled')
  const isOn = (wrapper) =>
    wrapper.find('.switch').classes().includes('switch--active')

  test('a compatible field can be switched on and submits its value', async () => {
    const wrapper = await mountSetting()

    expect(isDisabled(wrapper)).toBe(false)
    expect(isOn(wrapper)).toBe(false)
    expect(wrapper.text()).toContain('semanticSearchFieldSetting.label')
    expect(wrapper.text()).toContain('semanticSearchFieldSetting.description')
    expect(wrapper.getComponent(SemanticSearchFieldSetting).exists()).toBe(true)

    await wrapper.find('.switch').trigger('click')

    expect(isOn(wrapper)).toBe(true)
    expect(wrapper.vm.getChildFormsValues()).toStrictEqual({
      semantic_search_enabled: true,
    })
  })

  test('an enabled field starts on and can be switched off', async () => {
    const wrapper = await mountSetting(
      {},
      { semantic_search_enabled: true, semantic_search_status: 'ready' }
    )

    expect(isOn(wrapper)).toBe(true)

    await wrapper.find('.switch').trigger('click')

    expect(wrapper.vm.getChildFormsValues()).toStrictEqual({
      semantic_search_enabled: false,
    })
  })

  test('is disabled when the instance has no semantic search', async () => {
    setAvailable(false)

    const wrapper = await mountSetting()

    expect(isDisabled(wrapper)).toBe(true)
    expect(wrapper.text()).toContain('semanticSearchFieldSetting.unavailable')
  })

  test('can still be switched off when the instance lost semantic search', async () => {
    setAvailable(false)

    const wrapper = await mountSetting(
      {},
      { semantic_search_enabled: true, semantic_search_status: 'unavailable' }
    )

    expect(isDisabled(wrapper)).toBe(false)
    expect(isOn(wrapper)).toBe(true)
    expect(wrapper.text()).toContain(
      'semanticSearchFieldSetting.statusUnavailable'
    )
    await wrapper.find('.switch').trigger('click')
    expect(wrapper.vm.getChildFormsValues()).toStrictEqual({
      semantic_search_enabled: false,
    })
  })

  test('is disabled for an incompatible field type and submits nothing', async () => {
    const wrapper = await mountSetting({ type: 'number' })

    expect(isDisabled(wrapper)).toBe(true)
    expect(isOn(wrapper)).toBe(false)
    expect(wrapper.text()).toContain('semanticSearchFieldSetting.incompatible')
    expect(wrapper.vm.getChildFormsValues()).toStrictEqual({})
  })

  test('a formula with a number result is incompatible', async () => {
    const wrapper = await mountSetting({
      type: 'formula',
      formula_type: 'number',
    })

    expect(isDisabled(wrapper)).toBe(true)
    expect(wrapper.vm.getChildFormsValues()).toStrictEqual({})
  })

  test('a kept field stays editable while its value is not text', async () => {
    // Converted to a number, the setting is kept by the backend until it is text.
    const wrapper = await mountSetting(
      { type: 'formula', formula_type: 'number' },
      { semantic_search_enabled: true, semantic_search_status: 'incompatible' }
    )

    expect(isDisabled(wrapper)).toBe(false)
    expect(isOn(wrapper)).toBe(true)
    expect(wrapper.text()).toContain(
      'semanticSearchFieldSetting.statusIncompatible'
    )
    expect(wrapper.vm.getChildFormsValues()).toStrictEqual({
      semantic_search_enabled: true,
    })
  })

  test('shows the progress while the values are indexed', async () => {
    const wrapper = await mountSetting(
      {},
      { semantic_search_enabled: true, semantic_search_status: 'indexing' }
    )

    expect(
      wrapper.find('.semantic-search-field-setting__updating').exists()
    ).toBe(true)
    expect(wrapper.text()).toContain('semanticSearchFieldSetting.indexing')
  })

  test('shows no progress when the values are indexed', async () => {
    const wrapper = await mountSetting(
      {},
      { semantic_search_enabled: true, semantic_search_status: 'ready' }
    )

    expect(
      wrapper.find('.semantic-search-field-setting__updating').exists()
    ).toBe(false)
  })

  test('shows when the embeddings service failed', async () => {
    const wrapper = await mountSetting(
      {},
      { semantic_search_enabled: true, semantic_search_status: 'error' }
    )

    expect(wrapper.text()).toContain('semanticSearchFieldSetting.statusError')
  })

  test.each([
    ['ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE', 'unavailable'],
    ['ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED', 'incompatible'],
  ])('handles the error %s by showing it', async (code, key) => {
    const wrapper = await mountSetting()

    const handled = wrapper.vm.handleErrorByForm({ handler: { code } })
    await flushPromises()

    expect(handled).toBe(true)
    expect(wrapper.find('.control__messages--error').text()).toBe(
      `semanticSearchFieldSetting.${key}`
    )
    expect(
      wrapper.getComponent(SemanticSearchFieldSetting).emitted('show')
    ).toHaveLength(1)
  })

  test('leaves other errors to the form', async () => {
    const wrapper = await mountSetting()

    expect(
      wrapper.vm.handleErrorByForm({ handler: { code: 'ERROR_OTHER' } })
    ).toBe(false)
    expect(wrapper.find('.control__messages--error').exists()).toBe(false)
  })
})
