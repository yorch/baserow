import flushPromises from 'flush-promises'

import LocalBaserowSemanticSearchServiceForm from '@baserow/modules/semantic_search/components/LocalBaserowSemanticSearchServiceForm'
import { TestApp } from '@baserow/test/helpers/testApp'

describe('LocalBaserowSemanticSearchServiceForm', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
    testApp.store.commit('settings/SET_SETTINGS', {
      semantic_search: { available: true, max_results: 50 },
    })
  })

  afterEach(async () => {
    await testApp.afterEach()
  })

  async function mountForm(defaultValues = {}) {
    const wrapper = await testApp.mount(LocalBaserowSemanticSearchServiceForm, {
      props: {
        application: { id: 1 },
        serviceType: { supportedTables: (tables) => tables },
        defaultValues: { table_id: 1, integration_id: 1, ...defaultValues },
      },
    })
    await flushPromises()
    return wrapper
  }

  const fields = [
    {
      name: 'Searchable',
      type: 'text',
      semantic_search_enabled: true,
      semantic_search_status: 'ready',
    },
    { name: 'Plain', type: 'text', semantic_search_enabled: false },
    {
      name: 'Paused',
      type: 'text',
      semantic_search_enabled: true,
      semantic_search_status: 'incompatible',
    },
    {
      name: 'Indexing',
      type: 'long_text',
      semantic_search_enabled: true,
      semantic_search_status: 'indexing',
    },
  ]

  const multipleDropdowns = (wrapper) =>
    wrapper
      .findAllComponents({ name: 'Dropdown' })
      .filter((dropdown) => dropdown.props('multiple'))

  const itemNames = (dropdown) =>
    dropdown
      .findAllComponents({ name: 'DropdownItem' })
      .map((item) => item.props('name'))

  const lastValues = (wrapper) => {
    const emitted = wrapper.emitted('values-changed')
    return emitted[emitted.length - 1][0]
  }

  test('only fields with semantic search can be searched', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, fields)

    const wrapper = await mountForm()

    const [search, included] = multipleDropdowns(wrapper)
    expect(itemNames(search)).toStrictEqual(['Searchable', 'Indexing'])
    // Every field of the table can be returned.
    expect(itemNames(included)).toStrictEqual([
      'Searchable',
      'Plain',
      'Paused',
      'Indexing',
    ])
    expect(wrapper.text()).not.toContain(
      'localBaserowSemanticSearchForm.noFieldsTitle'
    )
  })

  test('explains how to enable it when no field can be searched', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, [fields[1]])

    const wrapper = await mountForm()

    expect(wrapper.text()).toContain(
      'localBaserowSemanticSearchForm.noFieldsTitle'
    )
    expect(wrapper.text()).toContain('localBaserowSemanticSearchForm.noFields')
    const [search] = multipleDropdowns(wrapper)
    expect(search.props('disabled')).toBe(true)
  })

  test('choosing fields sets whether all of them are used', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, fields)
    const wrapper = await mountForm()
    expect(lastValues(wrapper)).toMatchObject({
      search_all_fields: true,
      include_all_fields: true,
    })
    const [search, included] = multipleDropdowns(wrapper)

    search.vm.$emit('update:modelValue', [1])
    included.vm.$emit('update:modelValue', [1, 2])
    await flushPromises()

    expect(lastValues(wrapper)).toMatchObject({
      search_all_fields: false,
      search_field_ids: [1],
      include_all_fields: false,
      included_field_ids: [1, 2],
    })

    search.vm.$emit('update:modelValue', [])
    included.vm.$emit('update:modelValue', [])
    await flushPromises()

    expect(lastValues(wrapper)).toMatchObject({
      search_all_fields: true,
      search_field_ids: [],
      include_all_fields: true,
      included_field_ids: [],
    })
  })

  test('warns when none of the chosen fields can be used anymore', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, fields)

    const wrapper = await mountForm({
      search_all_fields: false,
      search_field_ids: [999],
      include_all_fields: false,
      included_field_ids: [998],
    })

    expect(wrapper.text()).toContain(
      'localBaserowSemanticSearchForm.searchFieldsGone'
    )
    expect(wrapper.text()).toContain(
      'localBaserowSemanticSearchForm.includedFieldsGone'
    )
  })

  test('does not warn when a chosen field still exists', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, fields)

    const wrapper = await mountForm({
      search_all_fields: false,
      search_field_ids: [1, 999],
      include_all_fields: false,
      included_field_ids: [2],
    })

    expect(wrapper.text()).not.toContain(
      'localBaserowSemanticSearchForm.searchFieldsGone'
    )
    expect(wrapper.text()).not.toContain(
      'localBaserowSemanticSearchForm.includedFieldsGone'
    )
  })

  test('changing the table clears both choices', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, fields)
    testApp.mockServer.createFields({ id: 1 }, { id: 2 }, [fields[0]])
    const wrapper = await mountForm({
      search_all_fields: false,
      search_field_ids: [1],
      include_all_fields: false,
      included_field_ids: [2],
    })

    const inner = wrapper.findComponent({ name: 'LocalBaserowServiceForm' })
    inner.vm.$emit('values-changed', { table_id: 2, integration_id: 1 })
    await flushPromises()

    expect(lastValues(wrapper)).toMatchObject({
      table_id: 2,
      search_field_ids: [],
      search_all_fields: true,
      included_field_ids: [],
      include_all_fields: true,
    })
  })

  test('the first table does not clear the choices', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, fields)

    const wrapper = await mountForm({
      search_all_fields: false,
      search_field_ids: [1],
    })

    expect(lastValues(wrapper)).toMatchObject({
      search_field_ids: [1],
      search_all_fields: false,
    })
  })

  test('has the defaults of the limits', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, fields)

    const wrapper = await mountForm()

    expect(lastValues(wrapper)).toMatchObject({
      max_results: 10,
      min_similarity: null,
    })
  })

  test('refuses a maximum of results that is too high', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, fields)
    const wrapper = await mountForm()
    const inputs = wrapper.findAll('input[type="number"]')

    await inputs[0].setValue('51')
    await flushPromises()

    expect(wrapper.text()).toContain('error.maxValueField')
    expect(wrapper.vm.isFormValid()).toBe(false)

    await inputs[0].setValue('50')
    await flushPromises()

    expect(wrapper.text()).not.toContain('error.maxValueField')
    expect(wrapper.vm.isFormValid()).toBe(true)
  })

  test('refuses a minimum similarity outside of 0 to 1', async () => {
    testApp.mockServer.createFields({ id: 1 }, { id: 1 }, fields)
    const wrapper = await mountForm()
    const inputs = wrapper.findAll('input[type="number"]')

    await inputs[1].setValue('1.5')
    await flushPromises()
    expect(wrapper.vm.isFormValid()).toBe(false)

    await inputs[1].setValue('0.5')
    await flushPromises()
    expect(wrapper.vm.isFormValid()).toBe(true)
    expect(lastValues(wrapper).min_similarity).toBe(0.5)

    await inputs[1].setValue('')
    await flushPromises()
    expect(wrapper.vm.isFormValid()).toBe(true)
    expect(lastValues(wrapper).min_similarity).toBeNull()
  })
})
