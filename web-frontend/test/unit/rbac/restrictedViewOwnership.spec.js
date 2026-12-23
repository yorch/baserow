import { describe, expect, test, vi } from 'vitest'

import { RestrictedViewOwnershipType } from '@baserow/modules/rbac/viewOwnershipTypes'
import RestrictedViewFilterContext from '@baserow/modules/rbac/components/view/RestrictedViewFilterContext'

const i18n = { t: (key) => key }

function makeType({ permissions = {}, fields = [] } = {}) {
  const $hasPermission = vi.fn((operation, context, workspaceId) =>
    permissions[operation] !== undefined ? permissions[operation] : true
  )
  const visibleFields = fields.filter((field) => field.visible !== false)
  const app = {
    $i18n: i18n,
    $hasPermission,
    $registry: {
      get: (namespace, type) => {
        if (namespace === 'view' && type === 'grid') {
          return {
            getVisibleFieldsInOrder: () => visibleFields,
          }
        }
        return undefined
      },
    },
  }
  return { type: new RestrictedViewOwnershipType({ app }), $hasPermission }
}

const database = { workspace: { id: 5 } }
const table = { id: 10 }
const view = { id: 7, type: 'grid', ownership_type: 'restricted' }

describe('RestrictedViewOwnershipType', () => {
  test('describes itself and is compatible with every non-form view', () => {
    const { type } = makeType()
    expect(type.getType()).toBe('restricted')
    expect(type.getName()).toBe('viewOwnershipType.restricted')
    expect(type.getDescription()).toBe(
      'viewOwnershipType.restrictedDescription'
    )
    expect(type.getIconClass()).toBe('iconoir-shield-check')
    expect(type.getListViewTypeSort()).toBe(30)
    expect(type.isCompatibleWithViewType({ getType: () => 'grid' })).toBe(true)
    expect(type.isCompatibleWithViewType({ getType: () => 'form' })).toBe(false)
  })

  test('real-time page is the restricted view page without full table access', () => {
    const { type, $hasPermission } = makeType()
    const payload = { page: 'table', params: { table_id: table.id } }

    expect(type.supportsPresenceFocus(database, table, view)).toBe(true)
    expect(
      type.enhanceRealtimePagePayload(database, table, view, payload)
    ).toEqual(payload)
    expect($hasPermission).toHaveBeenCalledWith(
      'database.table.listen_to_all',
      table,
      5
    )
    expect($hasPermission).toHaveBeenCalledWith(
      'database.table.view.create_filter',
      view,
      5
    )

    $hasPermission.mockImplementation(
      (operation) => operation === 'database.table.listen_to_all'
    )
    expect(type.supportsPresenceFocus(database, table, view)).toBe(false)
    expect(
      type.enhanceRealtimePagePayload(database, table, view, payload)
    ).toEqual({
      page: 'restricted_view',
      params: { restricted_view_id: view.id, table_id: table.id },
    })
  })

  test('fields need the view id only when table fields cannot be listed', () => {
    const { type } = makeType({ permissions: {} })
    expect(type.fetchingFieldsRequiresViewId(database, table, view)).toBe(false)
    makeType({ permissions: { 'database.table.list_fields': false } })
    const denied = makeType({
      permissions: { 'database.table.list_fields': false },
    })
    expect(
      denied.type.fetchingFieldsRequiresViewId(database, table, view)
    ).toBe(true)
    expect(type).toBeTruthy()
  })

  test('adhoc fields follow the visible fields', () => {
    const fields = [
      { id: 1, visible: true },
      { id: 2, visible: false },
    ]
    const { type } = makeType({
      fields,
      permissions: { 'database.table.view.update_field_options': false },
    })
    expect(type.getAdhocFields(view, fields, database)).toEqual([fields[0]])

    const editor = makeType({
      fields,
      permissions: { 'database.table.view.update_field_options': true },
    })
    expect(editor.type.getAdhocFields(view, fields, database)).toEqual(fields)
  })

  test('warns about hidden fields in sorts, group bys and decorations', () => {
    const fields = [
      { id: 1, visible: true },
      { id: 2, visible: false },
    ]
    const { type, $hasPermission } = makeType({
      fields,
      permissions: {
        'database.table.view.update_field_options': false,
      },
    })
    const viewWithHiddenRefs = {
      ...view,
      sortings: [{ field: 2 }],
      group_bys: [{ field: 2 }],
    }
    expect(
      type.getSortContextWarning(viewWithHiddenRefs, fields, database)
    ).toBe('viewSortContext.hiddenFieldWarning')
    expect(
      type.getGroupByContextWarning(viewWithHiddenRefs, fields, database)
    ).toBe('viewGroupByContext.hiddenFieldWarning')
    expect(
      type.getDecoratorContextWarning(viewWithHiddenRefs, fields, database)
    ).toBeNull()
    expect(
      type.getSortContextWarning(
        { ...view, sortings: [{ field: 1 }] },
        fields,
        database
      )
    ).toBeNull()

    $hasPermission.mockImplementation((operation) => {
      return operation === 'database.table.view.update_field_options'
    })
    expect(
      type.getDecoratorContextWarning(viewWithHiddenRefs, fields, database)
    ).toBe('viewDecorator.hiddenFieldWarning')
  })

  test('shows the filter context only when default values may be updated', () => {
    const { type } = makeType({
      permissions: { 'database.table.view.update_default_values': true },
    })
    expect(type.getFilterContextComponent(view, database)).toBe(
      RestrictedViewFilterContext
    )
    const denied = makeType({
      permissions: { 'database.table.view.update_default_values': false },
    })
    expect(denied.type.getFilterContextComponent(view, database)).toBeNull()
  })
})
