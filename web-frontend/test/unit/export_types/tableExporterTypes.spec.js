import { TestApp } from '@baserow/test/helpers/testApp'
import { GridViewType } from '@baserow/modules/database/viewTypes'
import {
  tableExporterTypes,
  JSONTableExporterType,
  XMLTableExporterType,
  ExcelTableExporterType,
  FileTableExporterType,
} from '@baserow/modules/export_types/tableExporterTypes'
import TableJSONExporter from '@baserow/modules/export_types/components/TableJSONExporter'
import TableXMLExporter from '@baserow/modules/export_types/components/TableXMLExporter'
import TableExcelExporter from '@baserow/modules/export_types/components/TableExcelExporter'
import TableFileExporter from '@baserow/modules/export_types/components/TableFileExporter'
import en from '@baserow/modules/export_types/locales/en.json'

describe('export types', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(() => {
    testApp.afterEach()
  })

  const context = () => ({
    app: { $i18n: { t: (key) => key } },
  })

  test('the four exporter types are described correctly', () => {
    expect(tableExporterTypes).toHaveLength(4)
    const expected = [
      [JSONTableExporterType, 'json', 'json', 'baserow-icon-file-code'],
      [XMLTableExporterType, 'xml', 'xml', 'baserow-icon-file-code'],
      [ExcelTableExporterType, 'excel', 'xlsx', 'baserow-icon-file-excel'],
      [FileTableExporterType, 'file', 'zip', 'baserow-icon-file-code'],
    ]
    for (const [Type, type, extension, icon] of expected) {
      const exporter = new Type(context())
      expect(exporter.getType()).toBe(type)
      expect(exporter.getFileExtension()).toBe(extension)
      expect(exporter.getIconClass()).toBe(icon)
      expect(exporter.getCanExportTable()).toBe(true)
      expect(exporter.getSupportedViews()).toEqual([GridViewType.getType()])
      expect(exporter.getName()).toBe(`exporterType.${type}`)
      expect(exporter.getFormComponent()).not.toBeNull()
      // Nothing is gated behind a license.
      expect(exporter.isDeactivated).toBeUndefined()
    }
  })

  test('every name has an english translation', () => {
    for (const Type of tableExporterTypes) {
      expect(en.exporterType[Type.getType()]).toBeTruthy()
    }
    expect(en.tableJSONExporter.encoding).toBeTruthy()
    expect(en.tableXMLExporter.encoding).toBeTruthy()
    expect(en.tableExcelExporter.includeHeader).toBeTruthy()
    expect(en.tableFileExporter.organizeFiles).toBeTruthy()
  })

  test('the types are registered in the exporter registry', () => {
    const registry = testApp.store.$registry
    for (const Type of tableExporterTypes) {
      registry.register('exporter', new Type({ app: testApp.getApp() }))
    }
    const registered = Object.keys(registry.getAll('exporter'))
    expect(registered).toEqual(
      expect.arrayContaining(['csv', 'json', 'xml', 'excel', 'file'])
    )
  })

  async function valuesOfForm(component, change) {
    const wrapper = await testApp.mount(component, {
      props: { loading: false },
    })
    // Changing a value makes the form emit all of its values.
    const checkbox = wrapper.find('.checkbox')
    await checkbox.trigger('click')
    const emitted = wrapper.emitted('values-changed')
    expect(emitted).toBeTruthy()
    return { values: emitted[emitted.length - 1][0], change }
  }

  test.each([
    [
      TableJSONExporter,
      {
        export_charset: 'utf-8',
        include_row_id: true,
        include_primary_field: true,
      },
    ],
    [
      TableXMLExporter,
      {
        export_charset: 'utf-8',
        include_row_id: true,
        include_primary_field: true,
      },
    ],
    [
      TableExcelExporter,
      {
        excel_include_header: true,
        include_row_id: true,
        include_primary_field: true,
      },
    ],
    [TableFileExporter, { organize_files: false }],
  ])('%# form has the right defaults', async (component, defaults) => {
    const wrapper = await testApp.mount(component, {
      props: { loading: false },
    })
    const parent = wrapper.vm.$.setupState
    expect(parent.values).toEqual(defaults)
  })

  test('toggling a checkbox emits the changed values', async () => {
    const { values } = await valuesOfForm(TableExcelExporter)
    expect(values).toEqual({
      excel_include_header: false,
      include_row_id: true,
      include_primary_field: true,
    })

    const { values: fileValues } = await valuesOfForm(TableFileExporter)
    expect(fileValues).toEqual({ organize_files: true })
  })
})
