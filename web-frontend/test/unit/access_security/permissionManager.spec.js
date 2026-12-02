import {
  WriteFieldValuesPermissionManagerType,
  WRITE_VALUES_OPERATION,
  SUBMIT_ANONYMOUS_VALUES_OPERATION,
} from '@baserow/modules/access_security/permissionManagerTypes'

describe('WriteFieldValuesPermissionManagerType', () => {
  const manager = new WriteFieldValuesPermissionManagerType({})
  const permissions = {
    [WRITE_VALUES_OPERATION]: { default: true, exceptions: [3] },
    [SUBMIT_ANONYMOUS_VALUES_OPERATION]: { default: true, exceptions: [4] },
  }

  test('denies the fields listed as exceptions', () => {
    expect(
      manager.hasPermission(permissions, WRITE_VALUES_OPERATION, { id: 3 })
    ).toBe(false)
    expect(
      manager.hasPermission(permissions, SUBMIT_ANONYMOUS_VALUES_OPERATION, {
        id: 4,
      })
    ).toBe(false)
  })

  test('has no opinion on the other fields and operations', () => {
    expect(
      manager.hasPermission(permissions, WRITE_VALUES_OPERATION, { id: 4 })
    ).toBeNull()
    expect(
      manager.hasPermission(permissions, 'other.operation', { id: 3 })
    ).toBeNull()
    expect(
      manager.hasPermission(permissions, WRITE_VALUES_OPERATION, null)
    ).toBeNull()
    expect(
      manager.hasPermission(null, WRITE_VALUES_OPERATION, { id: 3 })
    ).toBeNull()
  })
})
