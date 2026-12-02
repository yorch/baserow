<template>
  <div v-if="allowed">
    <a class="context__menu-item-link" @click="modal.show()">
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
import { SET_FIELD_RULES_OPERATION } from '@baserow/modules/date_dependency/utils/dateDependency'

const props = defineProps({
  table: { type: Object, required: true },
  database: { type: Object, required: true },
})

const { $hasPermission } = useNuxtApp()
const modal = ref(null)

const allowed = computed(() =>
  $hasPermission(
    SET_FIELD_RULES_OPERATION,
    props.table,
    props.database.workspace.id
  )
)
</script>
