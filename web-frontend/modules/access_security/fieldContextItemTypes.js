import { Registerable } from '@baserow/modules/core/registry'
import FieldPermissionsContextItem from '@baserow/modules/access_security/components/field_permissions/FieldPermissionsContextItem'

export class FieldPermissionsFieldContextItemType extends Registerable {
  static getType() {
    return 'field-permissions'
  }

  getComponent() {
    return FieldPermissionsContextItem
  }
}
