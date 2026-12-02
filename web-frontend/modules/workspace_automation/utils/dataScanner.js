export const SCAN_TYPES = ['pattern', 'list_of_values', 'list_table']
export const FREQUENCIES = ['manual', 'hourly', 'daily', 'weekly']

// The field types that can be the source of a "Baserow table" scan.
export const SOURCE_FIELD_TYPES = [
  'text',
  'url',
  'email',
  'number',
  'autonumber',
  'phone_number',
  'uuid',
]

export const SCAN_TYPE_LABELS = {
  pattern: 'dataScanner.scanTypePattern',
  list_of_values: 'dataScanner.scanTypeList',
  list_table: 'dataScanner.scanTypeTable',
}

export const FREQUENCY_LABELS = {
  manual: 'dataScanner.frequencyManual',
  hourly: 'dataScanner.frequencyHourly',
  daily: 'dataScanner.frequencyDaily',
  weekly: 'dataScanner.frequencyWeekly',
}

export function getEmptyScanValues() {
  return {
    name: '',
    scanType: 'pattern',
    pattern: '',
    listItemsText: '',
    sourceWorkspaceId: null,
    sourceDatabaseId: null,
    sourceTableId: null,
    sourceFieldId: null,
    frequency: 'manual',
    wholeWords: true,
    scanAllWorkspaces: true,
    workspaceIds: [],
  }
}

/** Converts a scan returned by the API to the values of the form. */
export function valuesFromScan(scan) {
  return {
    name: scan.name,
    scanType: scan.scan_type,
    pattern: scan.pattern || '',
    listItemsText: (scan.list_items || []).join('\n'),
    sourceWorkspaceId: scan.source_workspace_id ?? null,
    sourceDatabaseId: scan.source_database_id ?? null,
    sourceTableId: scan.source_table_id ?? null,
    sourceFieldId: scan.source_field_id ?? null,
    frequency: scan.frequency,
    wholeWords: scan.whole_words,
    scanAllWorkspaces: scan.scan_all_workspaces,
    workspaceIds: [...(scan.workspace_ids || [])],
  }
}

/** One value per line, blank lines are dropped. */
export function parseListItems(text) {
  return (text || '')
    .split('\n')
    .map((line) => line.trim())
    .filter((line) => line !== '')
}

/**
 * Validates the form values.
 * @returns {object} an object with the name of every invalid value set to `true`.
 */
export function validateScanValues(values) {
  const errors = {}
  if (!values.name.trim()) {
    errors.name = true
  }
  if (values.scanType === 'pattern' && !values.pattern.trim()) {
    errors.pattern = true
  }
  if (
    values.scanType === 'list_of_values' &&
    parseListItems(values.listItemsText).length === 0
  ) {
    errors.listItems = true
  }
  if (
    values.scanType === 'list_table' &&
    (!values.sourceTableId || !values.sourceFieldId)
  ) {
    errors.source = true
  }
  if (!values.scanAllWorkspaces && values.workspaceIds.length === 0) {
    errors.workspaces = true
  }
  return errors
}

/** Converts the values of the form to the body of the API. */
export function buildScanPayload(values) {
  const payload = {
    name: values.name.trim(),
    scan_type: values.scanType,
    frequency: values.frequency,
    whole_words: values.wholeWords,
    scan_all_workspaces: values.scanAllWorkspaces,
    workspace_ids: values.scanAllWorkspaces ? [] : values.workspaceIds,
  }
  if (values.scanType === 'pattern') {
    payload.pattern = values.pattern.trim()
  } else if (values.scanType === 'list_of_values') {
    payload.list_items = parseListItems(values.listItemsText)
  } else {
    payload.source_table_id = values.sourceTableId
    payload.source_field_id = values.sourceFieldId
  }
  return payload
}

export function getScanStatus(scan) {
  if (scan.is_running) {
    return 'running'
  }
  return scan.last_run_finished_at ? 'idle' : 'never'
}

/** The fields of the structure that can be the source of a scan. */
export function getCompatibleFields(table) {
  return (table?.fields || []).filter((field) =>
    SOURCE_FIELD_TYPES.includes(field.type)
  )
}

export function getResultRoute(result) {
  return {
    name: 'database-table-row',
    params: {
      databaseId: result.database_id,
      tableId: result.table_id,
      rowId: result.row_id,
    },
  }
}
