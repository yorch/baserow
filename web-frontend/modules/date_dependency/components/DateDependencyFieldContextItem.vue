<template>
  <div v-if="visible">
    <a class="context__menu-item-link" @click="open">
      <i class="context__menu-item-icon iconoir-git-fork"></i>
      {{ $t('dateDependencyModal.contextMenuItemLabel') }}
    </a>
    <DateDependencyModal ref="modal" :table="table" :database="database" />
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#imports'
import DateDependencyModal from '@baserow/modules/date_dependency/components/DateDependencyModal'
import {
  SET_FIELD_RULES_OPERATION,
  isFieldSuitableForRule,
} from '@baserow/modules/date_dependency/utils/dateDependency'

const props = defineProps({
  field: { type: Object, required: true },
  view: { type: Object, required: false, default: null },
  table: { type: Object, required: false, default: null },
  database: { type: Object, required: false, default: null },
})
defineEmits(['hide-context'])

const { $hasPermission } = useNuxtApp()
const modal = ref(null)

/**
 * Only shown for the fields that can be part of the rule: a date field without
 * time, a duration field with the `d h` format and a self referencing link row.
 */
const visible = computed(
  () =>
    !!props.table &&
    !!props.database &&
    isFieldSuitableForRule(props.field, props.table.id) &&
    $hasPermission(
      SET_FIELD_RULES_OPERATION,
      props.table,
      props.database.workspace.id
    )
)

const open = () => modal.value.show()
</script>
