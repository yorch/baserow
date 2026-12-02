<template>
  <div class="layout__col-2-scroll">
    <DataScansTable />
  </div>
</template>

<script setup>
import { useHead } from '#imports'
import DataScansTable from '@baserow/modules/workspace_automation/components/scanner/DataScansTable'

definePageMeta({
  layout: 'app',
  middleware: 'staff',
})

const { $i18n } = useNuxtApp()
useHead({ title: $i18n.t('dataScanner.title') })
</script>
