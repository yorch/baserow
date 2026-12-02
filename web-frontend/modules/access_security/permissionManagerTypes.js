import { PermissionManagerType } from '@baserow/modules/core/permissionManagerTypes'

export const WRITE_VALUES_OPERATION = 'database.table.field.write_values'
export const SUBMIT_ANONYMOUS_VALUES_OPERATION =
  'database.table.field.submit_anonymous_values'

/**
 * Answers the field value write operations from the lists of field ids computed
 * by the backend manager with the same name. It only ever denies, the other
 * managers decide when the field has no restriction.
 */
export class WriteFieldValuesPermissionManagerType extends PermissionManagerType {
  static getType() {
    return 'write_field_values'
  }

  getOrder() {
    return 100
  }

  hasPermission(permissions, operation, context, workspaceId) {
    if (
      operation !== WRITE_VALUES_OPERATION &&
      operation !== SUBMIT_ANONYMOUS_VALUES_OPERATION
    ) {
      return null
    }
    const rule = permissions && permissions[operation]
    if (!rule || !context || context.id === undefined) {
      return null
    }
    return rule.exceptions.includes(context.id) ? false : null
  }
}
