<template>
  <Context ref="context">
    <ul class="context__menu">
      <li
        v-for="item in authProviderTypes"
        :key="item.type"
        class="context__menu-item"
      >
        <a class="context__menu-item-link" @click.prevent="select(item.type)">
          <img
            class="auth-provider-icon auth-provider-icon--context"
            :src="getIcon(item.type)"
            alt=""
          />
          {{ getName(item.type) }}
        </a>
      </li>
    </ul>
  </Context>
</template>

<script setup>
import { ref } from 'vue'
import { useNuxtApp } from '#app'

defineProps({
  authProviderTypes: { type: Array, required: true },
})
const emit = defineEmits(['select'])

const { $registry } = useNuxtApp()
const context = ref(null)

const getIcon = (type) => $registry.get('authProvider', type).getIcon()
const getName = (type) => $registry.get('authProvider', type).getName()

function select(type) {
  context.value.hide()
  emit('select', type)
}

defineExpose({
  toggle: (...args) => context.value.toggle(...args),
  hide: () => context.value.hide(),
})
</script>
