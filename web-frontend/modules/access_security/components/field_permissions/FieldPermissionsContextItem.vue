<template>
  <div v-if="visible">
    <a class="context__menu-item-link" @click="open">
      <i class="context__menu-item-icon iconoir-lock"></i>
      {{ $t('fieldPermissions.contextItem') }}
    </a>
    <FieldPermissionsModal ref="modal" :field="field" />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#imports'
import FieldPermissionsModal from '@baserow/modules/access_security/components/field_permissions/FieldPermissionsModal'

const UPDATE_PERMISSIONS_OPERATION = 'database.table.field.update_permissions'

const props = defineProps({
  field: { type: Object, required: true },
  view: { type: Object, required: false, default: null },
  table: { type: Object, required: false, default: null },
  database: { type: Object, required: false, default: null },
})
const emit = defineEmits(['hide-context'])

const { $hasPermission } = useNuxtApp()
const modal = ref(null)

const visible = computed(
  () =>
    !!props.table &&
    !!props.database &&
    $hasPermission(
      UPDATE_PERMISSIONS_OPERATION,
      props.field,
      props.database.workspace.id
    )
)

function open() {
  emit('hide-context')
  modal.value.show()
}
</script>
