<template>
  <div class="assistant-messages">
    <template v-for="entry in entries" :key="entry.key">
      <ChatMessage v-if="entry.own" own>
        <div class="chat-message__bubble">{{ entry.message.content }}</div>
      </ChatMessage>
      <ChatMessage
        v-else
        :class="{ 'chat-message--steps': entry.groups.length }"
      >
        <ChatStepGroup
          v-for="group in entry.groups"
          :key="group.id"
          :title="group.title"
          :status="group.status"
          :description="group.description"
          :links="group.links"
          :changes-data="group.changesData"
          :failure-hint="group.failureHint"
          :lines="group.lines"
          :input="group.input"
          :item-errors="group.itemErrors || []"
        />
        <div
          v-if="entry.content || (entry.replying && !entry.groups.length)"
          class="chat-message__bubble"
          aria-live="polite"
          :aria-busy="entry.replying"
        >
          <ChatMarkdown v-if="entry.content" :content="entry.content" />
          <ChatTyping
            v-if="
              !entry.content ||
              (entry.replying && entry.groups.length && !entry.runningStep)
            "
          />
        </div>
        <div v-if="entry.notice" class="chat-message__note">
          {{ $t(entry.notice) }}
        </div>
        <template v-if="entry.content && !entry.replying" #actions>
          <AssistantMessageActions
            :message="entry.message"
            :can-undo="entry.canUndo"
          />
        </template>
      </ChatMessage>
    </template>
    <p class="assistant-messages__disclaimer">
      {{ $t('assistant.disclaimer') }}
    </p>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useStore } from 'vuex'
import { useI18n } from 'vue-i18n'
import { useNuxtApp } from '#app'
import ChatMessage from '@baserow/modules/core/components/chat/ChatMessage'
import ChatMarkdown from '@baserow/modules/core/components/chat/ChatMarkdown'
import ChatTyping from '@baserow/modules/core/components/chat/ChatTyping'
import ChatStepGroup from '@baserow/modules/core/components/chat/ChatStepGroup'
import AssistantMessageActions from '@baserow/modules/assistant/components/AssistantMessageActions'
import { groupToolSteps } from '@baserow/modules/core/toolPresentationTypes'
import {
  changedData,
  hasRunningStep,
  runOutcomeKey,
} from '@baserow/modules/assistant/utils/assistant'

const store = useStore()
const { $registry } = useNuxtApp()
const { t } = useI18n()

const messages = computed(() => store.getters['assistant/messages'])
const follower = computed(() => store.getters['assistant/activeFollower'])

function groups(steps) {
  return groupToolSteps(steps || [], $registry, t)
}

const entries = computed(() => {
  const list = []
  // Only the latest answer that changed data can still be undone.
  const lastChanging = messages.value.findLast(
    (message) => message.type !== 'human' && changedData(message)
  )
  for (const message of messages.value) {
    if (message.type === 'human') {
      list.push({ key: message.id, own: true, message })
      continue
    }
    list.push({
      key: message.id,
      own: false,
      message,
      groups: groups(message.steps),
      content: message.content,
      replying: false,
      runningStep: false,
      notice: runOutcomeKey(message.run_status, message.error_code),
      canUndo: message === lastChanging,
    })
  }
  const run = follower.value
  if (run) {
    const view = run.view
    list.push({
      key: `run-${run.runId}`,
      own: false,
      message: {},
      groups: groups(view.steps),
      content: view.text,
      replying: true,
      runningStep: hasRunningStep(view.steps),
      notice: null,
      canUndo: false,
    })
  }
  return list
})
</script>
