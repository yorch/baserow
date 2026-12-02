<template>
  <div class="dashboard-sharing__option">
    <SwitchInput small :value="hideLogo" @input="toggle">
      <i
        class="switch__icon dashboard-sharing__option-icon iconoir-eye-closed"
      />
      <span>{{ $t('premiumDashboardShareOptions.hideLogo') }}</span>
    </SwitchInput>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#app'
import DashboardService from '@baserow/modules/dashboard_charts/services/dashboard'
import { notifyIf } from '@baserow/modules/core/utils/error'

const props = defineProps({
  dashboard: { type: Object, required: true },
})
const emit = defineEmits(['update-dashboard'])

const { $client } = useNuxtApp()

const hideLogo = computed(() => !props.dashboard.show_logo)

/**
 * Shows the new state right away and puts the old one back when the backend
 * refuses the change.
 */
const toggle = async (checked) => {
  const previous = props.dashboard.show_logo
  emit('update-dashboard', { show_logo: !checked })
  try {
    await DashboardService($client).updatePremiumAttributes(
      props.dashboard.id,
      {
        show_logo: !checked,
      }
    )
  } catch (error) {
    emit('update-dashboard', { show_logo: previous })
    notifyIf(error, 'application')
  }
}
</script>
