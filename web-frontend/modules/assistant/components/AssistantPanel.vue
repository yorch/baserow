<template>
  <div class="assistant-panel">
    <header class="assistant-panel__header">
      <button
        v-if="view !== 'chat' || hasChat"
        type="button"
        class="assistant-panel__icon-button"
        :aria-label="$t('assistantPanel.newChat')"
        @click="newChat"
      >
        <i class="iconoir-plus"></i>
      </button>
      <h3 class="assistant-panel__title">
        {{ title }}
      </h3>
      <button
        type="button"
        class="assistant-panel__icon-button"
        :class="{ 'assistant-panel__icon-button--active': view === 'history' }"
        :aria-label="$t('assistantPanel.history')"
        :aria-pressed="view === 'history'"
        @click="toggleHistory"
      >
        <i class="iconoir-clock-rotate-right"></i>
      </button>
      <button
        type="button"
        class="assistant-panel__icon-button"
        :aria-label="$t('assistantPanel.close')"
        @click="close"
      >
        <i class="iconoir-cancel"></i>
      </button>
    </header>
    <div ref="body" class="assistant-panel__body">
      <AssistantChatHistory v-if="view === 'history'" @select="openChat" />
      <div v-else-if="loadingChat" class="assistant-panel__loading">
        <ChatTyping />
      </div>
      <AssistantMessageList v-else-if="messages.length || follower" />
      <AssistantWelcomeMessage v-else />
    </div>
    <footer v-if="view === 'chat'" class="assistant-panel__footer">
      <ChatComposer
        v-model="draft"
        :placeholder="$t('assistantPanel.placeholder')"
        :maxlength="MESSAGE_MAX_LENGTH"
        :can-send="draft.trim().length > 0"
        :sending="sending"
        :running="running"
        :stopping="stopping"
        :activity="activity"
        :error="error"
        :send-label="$t('assistantPanel.send')"
        :stop-label="$t('assistantPanel.stop')"
        @send="send"
        @stop="stop"
      />
    </footer>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { useStore } from 'vuex'
import { useI18n } from 'vue-i18n'
import { useRouter } from 'vue-router'
import { useNuxtApp } from '#app'
import { notifyIf } from '@baserow/modules/core/utils/error'
import ChatComposer from '@baserow/modules/core/components/chat/ChatComposer'
import ChatTyping from '@baserow/modules/core/components/chat/ChatTyping'
import AssistantChatHistory from '@baserow/modules/assistant/components/AssistantChatHistory'
import AssistantMessageList from '@baserow/modules/assistant/components/AssistantMessageList'
import AssistantWelcomeMessage from '@baserow/modules/assistant/components/AssistantWelcomeMessage'
import { openAssistantLocation } from '@baserow/modules/assistant/utils/assistantNavigation'
import { isStopping } from '@baserow/modules/assistant/utils/assistant'

const MESSAGE_MAX_LENGTH = 10000

const props = defineProps({
  workspace: { type: Object, required: true },
})

const store = useStore()
const router = useRouter()
const { t } = useI18n()
const { $bus, $client } = useNuxtApp()

const body = ref(null)
const view = ref('chat')
const draft = ref('')
const sending = ref(false)
const error = ref('')

const messages = computed(() => store.getters['assistant/messages'])
const follower = computed(() => store.getters['assistant/activeFollower'])
const loadingChat = computed(() => store.getters['assistant/isLoadingChat'])
const currentTitle = computed(() => store.getters['assistant/currentTitle'])
const pendingPrompt = computed(() => store.getters['assistant/pendingPrompt'])
const uiLocation = computed(() => store.getters['assistant/uiLocation'])
const hasChat = computed(() => messages.value.length > 0)
const running = computed(() => !!follower.value)
const stopping = computed(() => isStopping(follower.value))
const activity = computed(() => {
  if (!follower.value) return ''
  if (stopping.value) return t('assistant.statusStopping')
  const view = follower.value.view
  if (view?.progress) return view.progress
  return view?.text
    ? t('assistant.statusAnswering')
    : t('assistant.statusThinking')
})
const title = computed(() =>
  view.value === 'history'
    ? t('assistantPanel.history')
    : currentTitle.value || t('assistantPanel.title')
)

function scrollToBottom() {
  nextTick(() => {
    if (body.value) body.value.scrollTop = body.value.scrollHeight
  })
}

watch(() => messages.value.length, scrollToBottom)
watch(() => follower.value?.view?.text, scrollToBottom)
watch(() => follower.value?.view?.steps?.length, scrollToBottom)

watch(pendingPrompt, (prompt) => {
  if (!prompt) return
  draft.value = prompt
  store.dispatch('assistant/setPendingPrompt', '')
})

watch(uiLocation, async (location) => {
  if (!location) return
  await openAssistantLocation(router, location, { store, client: $client })
  store.dispatch('assistant/clearLocation')
})

async function send() {
  const content = draft.value.trim()
  if (!content || sending.value || running.value) return
  sending.value = true
  error.value = ''
  draft.value = ''
  try {
    await store.dispatch('assistant/sendMessage', { content })
  } catch (e) {
    draft.value = content
    if (e.response?.data?.error === 'ERROR_CHAT_RUN_LIMIT') {
      error.value = t('assistant.runLimitReached')
    } else {
      notifyIf(e)
    }
  } finally {
    sending.value = false
  }
}

function stop() {
  store.dispatch('assistant/cancelMessage').catch((e) => notifyIf(e))
}

function newChat() {
  view.value = 'chat'
  error.value = ''
  store.dispatch('assistant/clearChat')
}

function toggleHistory() {
  view.value = view.value === 'history' ? 'chat' : 'history'
  if (view.value === 'history') {
    store.dispatch('assistant/fetchChats', props.workspace.id).catch((e) => {
      notifyIf(e)
    })
  }
}

async function openChat(chatUuid) {
  view.value = 'chat'
  error.value = ''
  try {
    await store.dispatch('assistant/selectChat', chatUuid)
  } catch (e) {
    notifyIf(e)
  }
  scrollToBottom()
}

function close() {
  store.dispatch('assistant/setPanelOpen', false)
  $bus.$emit('toggle-right-sidebar', false)
}

onMounted(async () => {
  store.dispatch('assistant/setPanelOpen', true)
  try {
    await store.dispatch('assistant/restoreOpenChat', props.workspace.id)
  } catch (e) {
    notifyIf(e)
  }
  scrollToBottom()
})
</script>
