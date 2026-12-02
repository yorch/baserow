import { useNuxtApp } from '#app'

const schema = {
  type: 'array',
  items: {
    type: 'object',
    properties: {
      id: { type: 'number', title: 'Id' },
      row: {
        type: 'object',
        title: 'Row',
        properties: {
          id: { type: 'number', title: 'id' },
          field_1: {
            type: 'string',
            title: 'Name',
            original_type: 'text',
            metadata: { primary: true },
          },
          field_2: { type: 'boolean', title: 'Done', original_type: 'boolean' },
        },
      },
      score: { type: 'number', title: 'Score' },
      similarity: { type: 'number', title: 'Similarity' },
      matched_field: { type: 'string', title: 'Matched field' },
    },
  },
}

describe('LocalBaserowSemanticSearchServiceType', () => {
  let app = null
  let serviceType = null

  beforeEach(() => {
    app = useNuxtApp()
    serviceType = app.$registry.get('service', 'local_baserow_semantic_search')
  })

  afterEach(() => {
    app.$store.commit('settings/SET_SETTINGS', {})
  })

  const service = (values = {}) => ({
    type: 'local_baserow_semantic_search',
    table_id: 1,
    view_id: null,
    search_query: { formula: "'cat'" },
    max_results: 10,
    filters: [],
    schema,
    ...values,
  })

  test('is a registered list service', () => {
    expect(serviceType.name).toBe('serviceType.localBaserowSemanticSearch')
    expect(serviceType.description).toBe(
      'serviceType.localBaserowSemanticSearchDescription'
    )
    expect(serviceType.icon).toBe('iconoir-search')
    expect(serviceType.getOrder()).toBe(25)
    expect(serviceType.returnsList(service())).toBe(true)
    expect(serviceType.adhocHeaderComponent).toBeNull()
  })

  test('is available when the instance has semantic search', () => {
    expect(serviceType.isAvailable()).toBe(false)

    app.$store.commit('settings/SET_SETTINGS', {
      semantic_search: { available: true, max_results: 100 },
    })

    expect(serviceType.isAvailable()).toBe(true)
    expect(serviceType.getDeactivatedReason()).toBe(
      'serviceType.semanticSearchUnavailable'
    )
  })

  test('the result limit is the lowest of the instance and the service', () => {
    app.$store.commit('settings/SET_SETTINGS', {
      semantic_search: { available: true, max_results: 100 },
    })

    expect(serviceType.getMaxResultLimit(service({ max_results: 20 }))).toBe(20)
    expect(serviceType.getMaxResultLimit(service({ max_results: 500 }))).toBe(
      100
    )
  })

  test('has an error when the search query is missing', () => {
    expect(serviceType.getErrorMessage({ service: service() })).toBeFalsy()
    expect(
      serviceType.getErrorMessage({
        service: service({ search_query: { formula: '  ' } }),
      })
    ).toBe('serviceType.errorSearchQueryMissing')
    expect(
      serviceType.getErrorMessage({ service: service({ search_query: null }) })
    ).toBe('serviceType.errorSearchQueryMissing')
  })

  test('has the error of a missing table before the missing query', () => {
    expect(
      serviceType.getErrorMessage({
        service: service({ table_id: null, search_query: {} }),
      })
    ).toBe('serviceType.errorNoTableSelected')
  })

  test('changing the table resets the chosen fields and filters', () => {
    const oldValues = service({ table_id: 1 })
    const newValues = {
      table_id: 2,
      filters: [{ id: 1 }],
      sortings: [],
      search_field_ids: [1],
      search_all_fields: false,
      included_field_ids: [2],
      include_all_fields: false,
    }

    expect(serviceType.beforeUpdate(newValues, oldValues)).toMatchObject({
      filters: [],
      search_field_ids: [],
      search_all_fields: true,
      included_field_ids: [],
      include_all_fields: true,
    })
  })

  test('keeps the chosen fields when the table stays the same', () => {
    const values = {
      table_id: 1,
      filters: [],
      search_field_ids: [1],
      search_all_fields: false,
    }

    expect(
      serviceType.beforeUpdate({ ...values }, service({ table_id: 1 }))
    ).toMatchObject({ search_field_ids: [1], search_all_fields: false })
  })

  test('the default columns are the fields of the row', () => {
    const fields = serviceType.getDefaultCollectionFields(service())

    expect(fields.map((field) => field.name)).toStrictEqual(['Name', 'Done'])
    expect(fields[0].value.formula).toBe("get('current_record.row.field_1')")
    expect(fields[1].type).toBe('boolean')
  })

  test('the name of a record is the primary field value of its row', () => {
    expect(
      serviceType.getRecordName(service(), { id: 3, row: { Name: 'A cat' } })
    ).toBe('A cat')
    expect(serviceType.getRecordName(service(), { id: 3 })).toBe('')
    expect(serviceType.getRecordName(service({ schema: null }), {})).toBe('')
  })

  test('the path of a row field shows the name of the field', () => {
    expect(
      serviceType.prepareValuePath(service(), ['row', 'field_1', 'value'])
    ).toStrictEqual(['row', 'Name', 'value'])
    expect(
      serviceType.prepareValuePath(service(), ['row', 'unknown'])
    ).toStrictEqual(['row', 'unknown'])
    expect(serviceType.prepareValuePath(service(), ['score'])).toStrictEqual([
      'score',
    ])
  })

  test('the node of the service is registered after list rows', () => {
    const node = app.$registry.get('node', 'local_baserow_semantic_search')
    const listRows = app.$registry.get('node', 'local_baserow_list_rows')

    expect(node.getOrder()).toBe(5.5)
    expect(node.getOrder()).toBeGreaterThan(listRows.getOrder())
    expect(node.dataType).toBe('array')
    expect(node.labelTemplateName).toBe(
      'nodeType.localBaserowSemanticSearchLabel'
    )
    expect(node.serviceType).toBe(serviceType)
  })

  test('the agent tool is presented with its own texts', () => {
    const tool = app.$registry.get(
      'toolPresentation',
      'local_baserow_semantic_search'
    )
    const t = (key) => key

    expect(tool.offeredInSetup).toBe(true)
    expect(tool.getLabel(t)).toBe('agentSemanticSearch.tool')
    expect(tool.getActivity({ status: 'running' }, t)).toBe(
      'agentSemanticSearch.toolRunning'
    )
    expect(tool.getActivity({ status: 'done' }, t)).toBe(
      'agentSemanticSearch.toolDone'
    )
  })
})
