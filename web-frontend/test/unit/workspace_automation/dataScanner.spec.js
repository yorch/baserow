import { TestApp } from '@baserow/test/helpers/testApp'
import { DataScannerAdminType } from '@baserow/modules/workspace_automation/adminTypes'
import { DataScanNewResultsNotificationType } from '@baserow/modules/workspace_automation/notificationTypes'
import {
  buildScanPayload,
  getCompatibleFields,
  getEmptyScanValues,
  getResultRoute,
  getScanStatus,
  parseListItems,
  validateScanValues,
  valuesFromScan,
} from '@baserow/modules/workspace_automation/utils/dataScanner'

describe('scan form values', () => {
  test('a pattern scan needs a name and a pattern', () => {
    const values = getEmptyScanValues()
    expect(validateScanValues(values)).toEqual({ name: true, pattern: true })
    values.name = 'IBAN'
    values.pattern = 'AADD'
    expect(validateScanValues(values)).toEqual({})
  })

  test('a list scan needs at least one value', () => {
    const values = {
      ...getEmptyScanValues(),
      name: 'IDs',
      scanType: 'list_of_values',
      listItemsText: ' \n\n',
    }
    expect(validateScanValues(values)).toEqual({ listItems: true })
    expect(parseListItems(' a \n\nb\n')).toEqual(['a', 'b'])
  })

  test('a table scan needs a source field', () => {
    const values = {
      ...getEmptyScanValues(),
      name: 'T',
      scanType: 'list_table',
    }
    expect(validateScanValues(values)).toEqual({ source: true })
  })

  test('limited scopes need a workspace', () => {
    const values = {
      ...getEmptyScanValues(),
      name: 'N',
      pattern: 'D',
      scanAllWorkspaces: false,
    }
    expect(validateScanValues(values)).toEqual({ workspaces: true })
  })

  test('builds the payload for every scan type', () => {
    const base = { ...getEmptyScanValues(), name: ' N ' }
    expect(buildScanPayload({ ...base, pattern: ' DD ' })).toEqual({
      name: 'N',
      scan_type: 'pattern',
      frequency: 'manual',
      whole_words: true,
      scan_all_workspaces: true,
      workspace_ids: [],
      pattern: 'DD',
    })
    expect(
      buildScanPayload({
        ...base,
        scanType: 'list_of_values',
        listItemsText: 'a\nb',
        scanAllWorkspaces: false,
        workspaceIds: [1, 2],
      })
    ).toMatchObject({ list_items: ['a', 'b'], workspace_ids: [1, 2] })
    expect(
      buildScanPayload({
        ...base,
        scanType: 'list_table',
        sourceTableId: 3,
        sourceFieldId: 4,
      })
    ).toMatchObject({ source_table_id: 3, source_field_id: 4 })
  })

  test('round-trips a scan', () => {
    const values = valuesFromScan({
      name: 'N',
      scan_type: 'list_of_values',
      pattern: null,
      list_items: ['a', 'b'],
      frequency: 'daily',
      whole_words: false,
      scan_all_workspaces: false,
      workspace_ids: [5],
    })
    expect(values.listItemsText).toBe('a\nb')
    expect(values.workspaceIds).toEqual([5])
    expect(buildScanPayload(values)).toMatchObject({
      frequency: 'daily',
      whole_words: false,
      list_items: ['a', 'b'],
    })
  })
})

describe('helpers', () => {
  test('scan status', () => {
    expect(getScanStatus({ is_running: true })).toBe('running')
    expect(
      getScanStatus({ is_running: false, last_run_finished_at: 'x' })
    ).toBe('idle')
    expect(
      getScanStatus({ is_running: false, last_run_finished_at: null })
    ).toBe('never')
  })

  test('only text like fields are compatible sources', () => {
    const table = {
      fields: [
        { id: 1, type: 'text' },
        { id: 2, type: 'boolean' },
        { id: 3, type: 'uuid' },
      ],
    }
    expect(getCompatibleFields(table).map((f) => f.id)).toEqual([1, 3])
    expect(getCompatibleFields(null)).toEqual([])
  })

  test('result route points to the row', () => {
    expect(getResultRoute({ database_id: 1, table_id: 2, row_id: 3 })).toEqual({
      name: 'database-table-row',
      params: { databaseId: 1, tableId: 2, rowId: 3 },
    })
  })
})

describe('registration', () => {
  let testApp
  beforeEach(() => {
    testApp = new TestApp()
  })
  afterEach(() => {
    testApp.afterEach()
  })

  test('registers the admin type and the notification', () => {
    const registry = testApp.getRegistry()
    expect(registry.exists('admin', 'data-scanner')).toBe(true)
    expect(registry.exists('notification', 'data_scan_new_results')).toBe(true)
  })

  test('admin type points to the scanner route', () => {
    const type = new DataScannerAdminType({ app: { $i18n: { t: (k) => k } } })
    expect(type.getRouteName()).toBe('admin-data-scanner')
  })

  test('the notification links to the filtered results', () => {
    const type = new DataScanNewResultsNotificationType({ app: {} })
    expect(type.getRoute({ scan_id: 4, scan_name: 'X' })).toEqual({
      name: 'admin-data-scanner-results',
      query: { scan_id: 4, scan_name: 'X' },
    })
  })
})
