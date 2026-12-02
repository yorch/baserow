<template>
  <div class="assistant-history">
    <p v-if="loading" class="assistant-history__empty">
      {{ $t('assistantChatHistoryContext.loading') }}
    </p>
    <p v-else-if="!chats.length" class="assistant-history__empty">
      {{ $t('assistantChatHistoryContext.empty') }}
    </p>
    <ul v-else class="assistant-history__list">
      <li v-for="chat in chats" :key="chat.uuid">
        <button
          type="button"
          class="assistant-history__item"
          :class="{
            'assistant-history__item--active': chat.uuid === currentChatId,
          }"
          @click="$emit('select', chat.uuid)"
        >
          {{ chat.title }}
        </button>
      </li>
    </ul>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useStore } from 'vuex'

const store = useStore()
defineEmits(['select'])

const chats = computed(() => store.getters['assistant/chats'])
const loading = computed(() => store.getters['assistant/isLoadingChats'])
const currentChatId = computed(() => store.getters['assistant/currentChatId'])
</script>
