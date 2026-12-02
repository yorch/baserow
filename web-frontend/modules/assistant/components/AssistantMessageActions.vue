<template>
  <div class="assistant-actions">
    <ChatMessageFooter
      :text="message.content"
      :timestamp="message.timestamp"
      @error="notifyCopyFailed"
    >
      <template v-if="message.can_submit_feedback">
        <button
          v-tooltip="$t('assistantMessageActions.helpful')"
          type="button"
          class="chat-message__action"
          :class="{ 'chat-message__action--active': isLiked }"
          :aria-label="$t('assistantMessageActions.helpful')"
          :aria-pressed="isLiked"
          @click="like"
        >
          <i class="iconoir-thumbs-up"></i>
        </button>
        <button
          v-tooltip="$t('assistantMessageActions.notHelpful')"
          type="button"
          class="chat-message__action"
          :class="{ 'chat-message__action--active': isDisliked }"
          :aria-label="$t('assistantMessageActions.notHelpful')"
          :aria-pressed="isDisliked"
          @click="dislike"
        >
          <i class="iconoir-thumbs-down"></i>
        </button>
      </template>
      <button
        v-if="canUndo"
        type="button"
        class="chat-message__action assistant-actions__undo"
        @click="undo"
      >
        <i class="iconoir-undo"></i>
        {{ $t('assistantMessageActions.undo') }}
      </button>
    </ChatMessageFooter>
    <form
      v-if="feedbackOpen"
      class="assistant-actions__feedback"
      @submit.prevent="submitFeedback"
    >
      <p class="assistant-actions__feedback-title">
        {{ $t('assistantMessageActions.feedbackContextTitle') }}
      </p>
      <textarea
        v-model="feedbackText"
        class="assistant-actions__feedback-input"
        rows="3"
        :placeholder="$t('assistantMessageActions.feedbackContextPlaceholder')"
      ></textarea>
      <div class="assistant-actions__feedback-buttons">
        <button
          type="button"
          class="button button--ghost"
          @click="closeFeedback"
        >
          {{ $t('action.cancel') }}
        </button>
        <button type="submit" class="button">
          {{ $t('action.submit') }}
        </button>
      </div>
    </form>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useStore } from 'vuex'
import { useI18n } from 'vue-i18n'
import ChatMessageFooter from '@baserow/modules/core/components/chat/ChatMessageFooter'
import { notifyIf } from '@baserow/modules/core/utils/error'

const props = defineProps({
  message: { type: Object, required: true },
  /** Whether this answer is the latest one whose changes can still be undone. */
  canUndo: { type: Boolean, default: false },
})

const store = useStore()
const { t } = useI18n()

const feedbackOpen = ref(false)
const feedbackText = ref('')
const isLiked = computed(() => props.message.human_sentiment === 'LIKE')
const isDisliked = computed(() => props.message.human_sentiment === 'DISLIKE')

async function rate(sentiment, feedback = null) {
  try {
    await store.dispatch('assistant/submitFeedback', {
      messageId: props.message.id,
      sentiment,
      feedback,
    })
  } catch (error) {
    notifyIf(error)
  }
}

function like() {
  feedbackOpen.value = false
  rate(isLiked.value ? null : 'LIKE')
}

function dislike() {
  if (isDisliked.value) {
    feedbackOpen.value = false
    rate(null)
  } else {
    feedbackOpen.value = true
  }
}

function closeFeedback() {
  feedbackOpen.value = false
  feedbackText.value = ''
}

async function submitFeedback() {
  await rate('DISLIKE', feedbackText.value.trim() || null)
  closeFeedback()
}

function undo() {
  store
    .dispatch('undoRedo/undo', { showLoadingToast: true })
    .catch((error) => notifyIf(error))
}

function notifyCopyFailed() {
  store.dispatch('toast/error', {
    title: t('assistantMessageActions.copyFailed'),
    message: '',
  })
}
</script>
