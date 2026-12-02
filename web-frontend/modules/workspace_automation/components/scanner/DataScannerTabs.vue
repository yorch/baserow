<template>
  <div class="data-scanner__header">
    <h1 class="data-scanner__title">{{ $t('dataScanner.title') }}</h1>
    <ul class="data-scanner__tabs">
      <li
        v-for="tab in tabs"
        :key="tab.name"
        class="data-scanner__tab"
        :class="{ 'data-scanner__tab--active': $route.name === tab.name }"
      >
        <nuxt-link :to="{ name: tab.name }">{{ $t(tab.label) }}</nuxt-link>
      </li>
    </ul>
  </div>
</template>

<script setup>
const tabs = [
  { name: 'admin-data-scanner-scans', label: 'dataScanner.scansTab' },
  { name: 'admin-data-scanner-results', label: 'dataScanner.resultsTab' },
]
</script>
