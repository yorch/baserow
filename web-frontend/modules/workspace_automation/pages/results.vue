<template>
  <div class="layout__col-2-scroll">
    <DataScanResultsTable />
  </div>
</template>

<script setup>
import { useHead } from '#imports'
import DataScanResultsTable from '@baserow/modules/workspace_automation/components/scanner/DataScanResultsTable'

definePageMeta({
  layout: 'app',
  middleware: 'staff',
})

const { $i18n } = useNuxtApp()
useHead({ title: $i18n.t('dataScanner.title') })
</script>
