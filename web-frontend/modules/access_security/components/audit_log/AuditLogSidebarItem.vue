<template>
  <li v-if="visible" class="context__menu-item">
    <NuxtLink
      class="context__menu-item-link"
      :to="{
        name: 'workspace-audit-log',
        params: { workspaceId: workspace.id },
      }"
      @click="$emit('hide')"
    >
      <i class="context__menu-item-icon iconoir-journal"></i>
      {{ $t('auditLog.menuItem') }}
    </NuxtLink>
  </li>
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#imports'

const props = defineProps({
  workspace: { type: Object, required: true },
})
defineEmits(['hide'])

const { $hasPermission } = useNuxtApp()
const visible = computed(() =>
  $hasPermission(
    'workspace.list_audit_log_entries',
    props.workspace,
    props.workspace.id
  )
)
</script>
