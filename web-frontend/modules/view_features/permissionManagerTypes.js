import { PermissionManagerType } from '@baserow/modules/core/permissionManagerTypes'

export const OWNERSHIP_TYPE_PERSONAL = 'personal'

/**
 * The operations that the owner of a personal view can always do on it, even if their
 * role normally doesn't allow it. Must be kept in sync with the operations of the
 * backend `ViewOwnershipPermissionManagerType` that apply to the view itself.
 */
export const OPERATIONS_ALLOWED_ON_OWN_VIEW = [
  'database.table.view.create_filter',
  'database.table.view.create_sort',
  'database.table.view.create_decoration',
  'database.table.view.sort.update',
  'database.table.view.sort.delete',
  'database.table.view.update_field_options',
  'database.table.view.update',
  'database.table.view.delete',
  'database.table.view.duplicate',
  'database.table.view.filter.update',
  'database.table.view.filter.delete',
  'database.table.view.decoration.update',
  'database.table.view.decoration.delete',
  'database.table.view.update_default_values',
  'database.table.view.create_group_by',
  'database.table.view.group_by.update',
  'database.table.view.group_by.delete',
  'database.table.view.prioritize_sortings',
  'database.table.view.prioritize_group_bys',
  'database.table.view.create_filter_group',
  'database.table.view.filter_group.update',
  'database.table.view.filter_group.delete',
]

export class ViewOwnershipPermissionManagerType extends PermissionManagerType {
  static getType() {
    return 'view_ownership'
  }

  /**
   * Only the owner of a personal view may change it. For all the other operations and
   * views it's up to the other permission managers.
   */
  hasPermission(permissions, operation, context, workspaceId) {
    if (
      OPERATIONS_ALLOWED_ON_OWN_VIEW.includes(operation) &&
      context?.ownership_type === OWNERSHIP_TYPE_PERSONAL
    ) {
      return context.owned_by_id === this.app.$store.getters['auth/getUserId']
    }
    return null
  }
}
