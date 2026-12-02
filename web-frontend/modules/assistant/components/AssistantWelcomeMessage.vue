<template>
  <div class="assistant-welcome">
    <i class="assistant-welcome__icon iconoir-sparks" aria-hidden="true"></i>
    <h2 class="assistant-welcome__title">
      {{ $t('assistantWelcomeMessage.greet', { name }) }}
    </h2>
    <p class="assistant-welcome__question">
      {{ $t('assistantWelcomeMessage.question') }}
    </p>
    <p class="assistant-welcome__subtitle">
      {{ $t('assistantWelcomeMessage.subtitle') }}
    </p>
    <ChatSuggestions
      :suggestions="suggestions.map((item) => item.title)"
      @pick="pick"
    />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useStore } from 'vuex'
import { useI18n } from 'vue-i18n'
import ChatSuggestions from '@baserow/modules/core/components/chat/ChatSuggestions'

const store = useStore()
const { t } = useI18n()

const name = computed(() => store.getters['auth/getName'])
const hasTable = computed(() => !!store.getters['table/getSelected']?.id)
const hasDatabase = computed(
  () => store.getters['application/getSelected']?.type === 'database'
)

/** Prompts that fit what the user is looking at. */
const suggestions = computed(() => {
  const keys = hasTable.value
    ? ['WhichTables', 'CreateForm', 'CreateFilter']
    : hasDatabase.value
      ? ['CreateTable', 'WhichTables', 'CreateAutomation']
      : ['CreateDatabase', 'CreateAutomation', 'InviteUsers']
  return keys.map((key) => ({
    title: t(`assistantWelcomeMessage.prompt${key}Title`),
    prompt: t(`assistantWelcomeMessage.prompt${key}`),
  }))
})

function pick(title) {
  const suggestion = suggestions.value.find((item) => item.title === title)
  if (suggestion)
    store.dispatch('assistant/setPendingPrompt', suggestion.prompt)
}
</script>
