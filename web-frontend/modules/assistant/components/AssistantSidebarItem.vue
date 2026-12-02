<template>
  <li class="tree__item">
    <div class="tree__action sidebar__action">
      <a
        href="#"
        class="tree__link"
        :class="{ active: isPanelOpen }"
        :aria-pressed="isPanelOpen"
        @click.prevent="toggle"
      >
        <i class="tree__icon iconoir-sparks"></i>
        <span class="tree__link-text">
          <span class="sidebar__item-name">{{
            $t('assistantSidebarItem.title')
          }}</span>
        </span>
      </a>
    </div>
  </li>
</template>

<script setup>
import { computed } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#app'

const store = useStore()
const { $bus } = useNuxtApp()

const isPanelOpen = computed(() => store.getters['assistant/isPanelOpen'])

function toggle() {
  const open = !isPanelOpen.value
  store.dispatch('assistant/setPanelOpen', open)
  $bus.$emit('toggle-right-sidebar', open)
}
</script>
