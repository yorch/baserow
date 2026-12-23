<template>
  <li class="tree__item">
    <div class="tree__action sidebar__action">
      <a
        href="#"
        class="tree__link"
        :class="{ active: rightSidebarOpen }"
        :aria-pressed="rightSidebarOpen"
        @click.prevent="toggle()"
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
import { nextTick, onMounted, watch } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#app'
import { readPanelOpen } from '@baserow/modules/assistant/utils/assistant'

const props = defineProps({
  workspace: { type: Object, required: true },
  rightSidebarOpen: { type: Boolean, default: false },
})

const store = useStore()
const { $bus } = useNuxtApp()

/**
 * The tab's own state wins, so a reload reopens what this tab showed even when
 * another tab closed the assistant since.
 */
function opensOnLoad() {
  const openInThisTab = readPanelOpen()
  if (openInThisTab !== null) return openInThisTab
  try {
    return localStorage.getItem('baserow.rightSidebarOpen') !== 'false'
  } catch {
    return true
  }
}

function toggle(value = !props.rightSidebarOpen) {
  store.dispatch('assistant/setPanelOpen', value)
  $bus.$emit('toggle-right-sidebar', value)
}

watch(
  () => props.rightSidebarOpen,
  (open) => {
    store.dispatch('assistant/setPanelOpen', open)
  }
)

onMounted(() => {
  if (opensOnLoad()) {
    nextTick(() => toggle(true))
  }
})
</script>
