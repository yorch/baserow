import { describe, expect, test, beforeAll } from 'vitest'
import { useNuxtApp } from '#app'

import { FileInputElementType } from '@baserow/modules/builder_extras/elementTypes'

describe('builder extras registrations', () => {
  let app
  beforeAll(() => {
    app = useNuxtApp()
  })

  test.each([
    ['service', 'code'],
    ['service', 'xls_file_reader'],
    ['workflowAction', 'code'],
    ['workflowAction', 'xls_file_reader'],
    ['node', 'code'],
    ['node', 'xls_file_reader'],
    ['element', 'html'],
    ['element', 'graph'],
    ['element', 'input_file'],
    ['builderSettings', 'custom_code'],
    ['webhookEvent', 'view.rows_entered'],
  ])('%s %s is registered', (namespace, type) => {
    expect(app.$registry.exists(namespace, type)).toBe(true)
  })

  test('service types', () => {
    const code = app.$registry.get('service', 'code')
    expect(code.getOrder()).toBe(4)
    expect(code.icon).toBe('iconoir-code')
    expect(code.getErrorMessage({ service: { code: '  ' } })).toBe(
      'serviceType.errorCodeMissing'
    )
    expect(code.getErrorMessage({ service: { code: 'x' } })).toBeNull()
    // Not loaded yet.
    expect(code.getErrorMessage({ service: undefined })).toBeNull()

    const xls = app.$registry.get('service', 'xls_file_reader')
    expect(xls.getOrder()).toBe(7)
    expect(xls.icon).toBe('iconoir-page')
    expect(xls.returnsList({})).toBe(true)
    expect(xls.hiddenInDataSourcePicker).toBe(true)
    expect(xls.getResult({}, { results: [1] })).toEqual([1])
    expect(xls.getErrorMessage({ service: { file: { formula: '' } } })).toBe(
      'serviceType.errorXLSFileMissing'
    )
    expect(
      xls.getErrorMessage({ service: { file: { formula: "'a'" } } })
    ).toBeNull()
  })

  test('workflow action and node orders', () => {
    expect(app.$registry.get('workflowAction', 'code').getOrder()).toBe(65)
    expect(
      app.$registry.get('workflowAction', 'xls_file_reader').getOrder()
    ).toBe(80)
    const codeNode = app.$registry.get('node', 'code')
    expect(codeNode.getOrder()).toBe(6.4)
    expect(codeNode.name).toBe('nodeType.codeLabel')
    const xlsNode = app.$registry.get('node', 'xls_file_reader')
    expect(xlsNode.getOrder()).toBe(10)
    expect(xlsNode.dataType).toBe('array')
  })

  test('the code action is in error for an untrusted application', () => {
    const action = app.$registry.get('workflowAction', 'code')
    expect(
      action.getErrorMessage(
        { service: { code: 'x' } },
        { builder: { untrusted_content: true } }
      )
    ).toBe('builderUntrustedContent.warning')
  })

  test('custom code builder setting', () => {
    const setting = app.$registry.get('builderSettings', 'custom_code')
    expect(setting.getOrder()).toBe(17)
    expect(setting.icon).toBe('iconoir-code-brackets')
    expect(setting.component).toBeTruthy()
  })

  test('rows enter view webhook event', () => {
    const event = app.$registry.get('webhookEvent', 'view.rows_entered')
    expect(event.getName()).toBe('webhook.rowsEnterViewEventType')
    expect(event.getHasRelatedView()).toBe(true)
    const payload = event.getExamplePayload(
      { workspace: { id: 1 } },
      { id: 2, database_id: 3 },
      { id: 4 }
    )
    expect(payload.event_type).toBe('view.rows_entered')
    expect(payload.rows).toEqual([{ id: 4 }])
    expect(payload.total_count).toBe(1)
    expect(payload.view).toBeTruthy()
  })
})

describe('html element type', () => {
  let type
  beforeAll(() => {
    type = useNuxtApp().$registry.get('element', 'html')
  })

  test('errors', () => {
    expect(type.getErrorMessage({ html: { formula: '' } }, {})).toBe(
      'elementType.errorHtmlContentMissing'
    )
    expect(
      type.getErrorMessage(
        { html: { formula: "'<b>x</b>'" } },
        { builder: { untrusted_content: true } }
      )
    ).toBe('builderUntrustedContent.warning')
  })

  test('is author code', () => {
    expect(type.hasAuthorCode({})).toBe(true)
  })
})

describe('graph element type', () => {
  test('default values add one bar series', () => {
    const type = useNuxtApp().$registry.get('element', 'graph')
    const values = type.getDefaultValues({}, {})
    expect(values.labels).toBe("'label 1,label 2,label 3'")
    expect(values.series).toHaveLength(1)
    expect(values.series[0]).toMatchObject({
      label: "'Series 1'",
      values: "'10,20,30'",
      color: 'primary',
      chart_type: 'BAR',
    })
    expect(values.series[0].uid).toBeTruthy()
  })
})

describe('file input element type', () => {
  let type
  beforeAll(() => {
    type = useNuxtApp().$registry.get('element', 'input_file')
  })

  test('is a file input', () => {
    expect(type).toBeInstanceOf(FileInputElementType)
    expect(type.isFormElement).toBe(true)
    expect(type.formDataType({ multiple: false })).toBe('file')
    expect(type.formDataType({ multiple: true })).toBe('array')
    expect(type.getDataSchema({ multiple: false })).toEqual({ type: 'file' })
    expect(type.getDataSchema({ multiple: true })).toEqual({
      type: 'array',
      items: { type: 'file' },
    })
  })

  test('required and size validation', () => {
    const element = { required: true, multiple: false, max_filesize: 1 }
    expect(type.isValid(element, null)).toBe(false)
    expect(type.isValid({ ...element, required: false }, null)).toBe(true)
    expect(type.isValid(element, { name: 'a', size: 1024 * 1024 })).toBe(true)
    expect(type.isValid(element, { name: 'a', size: 1024 * 1024 + 1 })).toBe(
      false
    )
    const multiple = { ...element, multiple: true }
    expect(type.isValid(multiple, [])).toBe(false)
    expect(
      type.isValid(multiple, [
        { name: 'a', size: 10 },
        { name: 'b', size: 2 * 1024 * 1024 },
      ])
    ).toBe(false)
    expect(type.isValid(multiple, [{ name: 'a', size: 10 }])).toBe(true)
  })

  test('new files move to the multipart map, existing ones keep their url', () => {
    const files = {}
    const data = new File(['x'], 'a.txt')
    const result = type.beforeActionDispatchContext(
      { multiple: true },
      [
        { __file__: true, name: 'a.txt', size: 1, data },
        { __file__: true, name: 'b.txt', url: 'https://x.test/b.txt' },
      ],
      files
    )
    expect(Object.keys(files)).toHaveLength(1)
    const [key] = Object.keys(files)
    expect(files[key]).toBe(data)
    expect(result[0]).toEqual({
      __file__: true,
      name: 'a.txt',
      size: 1,
      file: key,
    })
    expect(result[0].data).toBeUndefined()
    expect(result[1]).toEqual({
      __file__: true,
      name: 'b.txt',
      url: 'https://x.test/b.txt',
    })
  })

  test('a single file and an empty value', () => {
    const files = {}
    expect(type.beforeActionDispatchContext({}, null, files)).toBeNull()
    const data = new File(['x'], 'a.txt')
    const result = type.beforeActionDispatchContext(
      {},
      { __file__: true, name: 'a.txt', data },
      files
    )
    expect(result.file).toBe(Object.keys(files)[0])
  })

  test('initial value from the default name and url', () => {
    const resolved = {
      names: ['first.png', 'second'],
      urls: ['https://x.test/a/first.png', 'https://x.test/b/second.pdf?x=1'],
    }
    type.resolveFormula = (formula) => resolved[formula.key]
    const element = {
      default_name: { key: 'names' },
      default_url: { key: 'urls' },
    }
    expect(
      type.getInitialFormDataValue({ ...element, multiple: true }, {})
    ).toEqual([
      { __file__: true, name: 'first.png', url: resolved.urls[0] },
      { __file__: true, name: 'second', url: resolved.urls[1] },
    ])
    expect(
      type.getInitialFormDataValue({ ...element, multiple: false }, {})
    ).toEqual({ __file__: true, name: 'first.png', url: resolved.urls[0] })

    // The name comes from the url when it's missing.
    resolved.names = []
    expect(
      type.getInitialFormDataValue({ ...element, multiple: false }, {}).name
    ).toBe('first.png')

    resolved.urls = []
    expect(
      type.getInitialFormDataValue({ ...element, multiple: true }, {})
    ).toEqual([])
    expect(
      type.getInitialFormDataValue({ ...element, multiple: false }, {})
    ).toBeNull()
    delete type.resolveFormula
  })
})
