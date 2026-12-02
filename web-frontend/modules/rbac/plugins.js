import { BaserowPlugin } from '@baserow/modules/core/plugins'
import ManageMembersApplicationItem from '@baserow/modules/rbac/components/context/ManageMembersApplicationItem'
import ManageMembersTableItem from '@baserow/modules/rbac/components/context/ManageMembersTableItem'
import ManageMembersViewItem from '@baserow/modules/rbac/components/context/ManageMembersViewItem'

export class RbacPlugin extends BaserowPlugin {
  static getType() {
    return 'rbac'
  }

  getAdditionalApplicationContextComponents(workspace, application) {
    return this.app.$hasPermission(
      'application.read_role',
      application,
      workspace.id
    )
      ? [ManageMembersApplicationItem]
      : []
  }

  getAdditionalApplicationChildContextComponents(workspace, application, item) {
    return item &&
      item.id &&
      application.type === 'database' &&
      this.app.$hasPermission('database.table.read_role', item, workspace.id)
      ? [ManageMembersTableItem]
      : []
  }

  // Only the views with restricted access carry roles of their own.
  getAdditionalViewContextComponents(workspace, table, view) {
    return view.ownership_type === 'restricted' &&
      this.app.$hasPermission(
        'database.table.view.read_role',
        view,
        workspace.id
      )
      ? [ManageMembersViewItem]
      : []
  }
}
