import { defineNuxtPlugin } from '#app'
import { AccessSecurityPlugin } from '@baserow/modules/access_security/plugins'
import { AuditLogAdminType } from '@baserow/modules/access_security/adminTypes'
import { WriteFieldValuesPermissionManagerType } from '@baserow/modules/access_security/permissionManagerTypes'
import { FieldPermissionsFieldContextItemType } from '@baserow/modules/access_security/fieldContextItemTypes'

export default defineNuxtPlugin({
  name: 'access_security',
  dependsOn: ['core', 'database'],
  setup(nuxtApp) {
    const { $registry } = nuxtApp
    const context = { app: nuxtApp }

    $registry.register('plugin', new AccessSecurityPlugin(context))
    $registry.register('admin', new AuditLogAdminType(context))
    $registry.register(
      'permissionManager',
      new WriteFieldValuesPermissionManagerType(context)
    )
    $registry.register(
      'fieldContextItem',
      new FieldPermissionsFieldContextItemType(context)
    )
  },
})
