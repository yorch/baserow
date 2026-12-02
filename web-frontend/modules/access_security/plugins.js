import { BaserowPlugin } from '@baserow/modules/core/plugins'
import AuditLogSidebarItem from '@baserow/modules/access_security/components/audit_log/AuditLogSidebarItem'

export class AccessSecurityPlugin extends BaserowPlugin {
  static getType() {
    return 'access_security'
  }

  getSidebarWorkspaceMenuComponents(workspace, menu) {
    return menu === 'settings' ? [AuditLogSidebarItem] : []
  }
}
