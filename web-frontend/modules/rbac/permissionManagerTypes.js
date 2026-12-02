import { PermissionManagerType } from '@baserow/modules/core/permissionManagerTypes'

/**
 * Reads the permissions object of the backend `RolePermissionManagerType`. For
 * every operation it holds a `default` and the ids of the objects that are
 * `exceptions` to it: an operation is allowed on an object when the default is
 * allowed and the object isn't an exception, or when the default is denied and
 * the object is an exception.
 */
export class RolePermissionManagerType extends PermissionManagerType {
  static getType() {
    return 'role'
  }

  hasPermission(permissions, operation, context, workspaceId) {
    const entry = permissions?.[operation]
    if (!entry) {
      return false
    }
    const isException =
      context?.id !== undefined &&
      context?.id !== null &&
      (entry.exceptions || []).includes(context.id)
    return entry.default ? !isException : isException
  }
}

/**
 * Whether the permissions object of the `role` manager allows the operation on
 * anything of the workspace, which is the case when it's allowed by default or
 * on at least one object.
 */
export function isAllowedSomewhere(permissions, operation) {
  const entry = permissions?.[operation]
  return Boolean(
    entry && (entry.default || (entry.exceptions || []).length > 0)
  )
}
