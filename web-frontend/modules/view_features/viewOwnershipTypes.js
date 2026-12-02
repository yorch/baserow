import { ViewOwnershipType } from '@baserow/modules/database/viewOwnershipTypes'
import ViewOwnershipMenuLink from '@baserow/modules/view_features/components/ViewOwnershipMenuLink'

export class PersonalViewOwnershipType extends ViewOwnershipType {
  static getType() {
    return 'personal'
  }

  getName() {
    const { $i18n: i18n } = this.app
    return i18n.t('viewOwnershipType.personal')
  }

  getDescription() {
    const { $i18n: i18n } = this.app
    return i18n.t('viewOwnershipType.personalDescription')
  }

  getIconClass() {
    return 'iconoir-user'
  }

  /**
   * Personal views are listed before the collaborative ones (which use the default
   * of 50).
   */
  getListViewTypeSort() {
    return 40
  }

  getChangeOwnershipTypeMenuItemComponent() {
    return ViewOwnershipMenuLink
  }

  /**
   * Who may create personal views is decided by the permission managers of the
   * backend, so a role based manager can restrict it.
   */
  userCanTryCreate(table, workspaceId) {
    return this.app.$hasPermission(
      'database.table.create_and_use_personal_view',
      table,
      workspaceId
    )
  }
}
