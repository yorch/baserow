<template>
  <span v-if="visible" class="date-dependency-field-icon">
    <a
      v-tooltip="tooltip"
      tooltip-position="bottom-cursor"
      class="date-dependency-field-icon__link"
      :class="{
        'date-dependency-field-icon__link--error': invalid,
        'date-dependency-field-icon__link--disabled': !canEdit,
      }"
      @click.stop="open"
    >
      <i class="iconoir-git-fork"></i>
    </a>
    <DateDependencyModal
      v-if="canEdit"
      ref="modal"
      :table="table"
      :database="database"
    />
  </span>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#imports'
import DateDependencyModal from '@baserow/modules/date_dependency/components/DateDependencyModal'
import {
  SET_FIELD_RULES_OPERATION,
  getDateDependencyRule,
  isFieldInRule,
} from '@baserow/modules/date_dependency/utils/dateDependency'

const props = defineProps({
  workspace: { type: Object, required: false, default: null },
  database: { type: Object, required: false, default: null },
  table: { type: Object, required: false, default: null },
  view: { type: Object, required: false, default: null },
  field: { type: Object, required: true },
})

const store = useStore()
const { $hasPermission, $i18n } = useNuxtApp()
const modal = ref(null)

const rule = computed(() =>
  props.table ? getDateDependencyRule(store, props.table.id) : null
)
const visible = computed(
  () =>
    !!rule.value &&
    rule.value.is_active &&
    isFieldInRule(rule.value, props.field)
)
const invalid = computed(() => !!rule.value && rule.value.is_valid === false)
const canEdit = computed(
  () =>
    !!props.table &&
    !!props.database &&
    $hasPermission(
      SET_FIELD_RULES_OPERATION,
      props.table,
      props.database.workspace.id
    )
)
const tooltip = computed(() => {
  if (invalid.value) {
    return `${$i18n.t('dateDependencyModal.dependencyFieldTooltipError')}: ${
      rule.value.error_text || ''
    }`
  }
  return canEdit.value
    ? $i18n.t('dateDependencyModal.dependencyFieldTooltip')
    : $i18n.t('dateDependencyModal.dependencyFieldForReaderTooltip')
})

const open = () => {
  if (canEdit.value && modal.value) {
    modal.value.show()
  }
}
</script>
