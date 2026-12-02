<template>
  <li v-if="allowed" class="context__menu-item">
    <a class="context__menu-item-link" @click="open">
      <i class="context__menu-item-icon iconoir-git-fork"></i>
      {{ $t('dateDependencyModal.contextMenuItemLabel') }}
    </a>
    <DateDependencyModal ref="modal" :table="table" :database="database" />
  </li>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#imports'
import DateDependencyModal from '@baserow/modules/date_dependency/components/DateDependencyModal'
import { SET_FIELD_RULES_OPERATION } from '@baserow/modules/date_dependency/utils/dateDependency'

const props = defineProps({
  table: { type: Object, required: true },
  database: { type: Object, required: true },
  view: { type: Object, required: false, default: null },
  workspace: { type: Object, required: false, default: null },
})
defineEmits(['hide-context'])

const { $hasPermission } = useNuxtApp()
const modal = ref(null)

const allowed = computed(() =>
  $hasPermission(
    SET_FIELD_RULES_OPERATION,
    props.table,
    props.database.workspace.id
  )
)

const open = () => modal.value.show()
</script>
