<template>
  <div
    class="public-agent-chat"
    :class="{
      'public-agent-chat--embedded': embedded,
      'public-agent-chat--plain': info?.background === 'plain',
    }"
    :style="styleVariables"
  >
    <div v-if="state === 'loading'" class="public-agent-chat__status">
      {{ $t('publicAgentChat.loading') }}
    </div>
    <div
      v-else-if="state === 'notFound'"
      class="public-agent-chat__status"
      role="alert"
    >
      {{ $t('publicAgentChat.notFound') }}
    </div>
    <div
      v-else-if="state === 'error'"
      class="public-agent-chat__status"
      role="alert"
    >
      {{ $t('publicAgentChat.error') }}
      <Button
        type="secondary"
        size="small"
        button-type="button"
        @click="init"
        >{{ $t('publicAgentChat.retry') }}</Button
      >
    </div>
    <form
      v-else-if="state === 'password'"
      class="public-agent-chat__password"
      @submit.prevent="authorize(password)"
    >
      <h1 class="public-agent-chat__title">
        {{ $t('publicAgentChat.passwordTitle') }}
      </h1>
      <FormInput
        v-model="password"
        type="password"
        autocomplete="current-password"
        :placeholder="$t('publicAgentChat.password')"
        :error="!!passwordError"
      />
      <p v-if="passwordError" class="public-agent-chat__error" role="alert">
        {{ $t(`publicAgentChat.password_${passwordError}`) }}
      </p>
      <Button type="primary" button-type="submit" :disabled="!password">{{
        $t('publicAgentChat.unlock')
      }}</Button>
    </form>
    <div v-else class="public-agent-chat__chat">
      <header class="public-agent-chat__header">
        <h1 class="public-agent-chat__title">{{ info.title }}</h1>
        <button
          v-if="embedded"
          type="button"
          class="public-agent-chat__close"
          :aria-label="$t('publicAgentChat.close')"
          @click="close"
        >
          <i class="iconoir-cancel" />
        </button>
      </header>
      <div
        ref="scroller"
        class="public-agent-chat__messages"
        role="log"
        aria-live="polite"
      >
        <p v-if="info.welcome_text" class="public-agent-chat__welcome">
          {{ info.welcome_text }}
        </p>
        <div
          v-if="!messages.length && info.suggested_messages.length"
          class="public-agent-chat__suggestions"
        >
          <button
            v-for="suggestion in info.suggested_messages"
            :key="suggestion"
            type="button"
            class="public-agent-chat__suggestion"
            :disabled="sending || replying"
            @click="submit(suggestion)"
          >
            {{ suggestion }}
          </button>
        </div>
        <div
          v-for="message in messages"
          :key="message.id"
          class="public-agent-chat__message"
          :class="`public-agent-chat__message--${message.role}`"
        >
          {{ message.content }}
        </div>
        <div
          v-if="replying"
          class="public-agent-chat__message public-agent-chat__message--assistant public-agent-chat__message--writing"
        >
          {{ reply || $t('publicAgentChat.thinking') }}
        </div>
      </div>
      <p v-if="sendError" class="public-agent-chat__error" role="alert">
        {{ $t(`publicAgentChat.send_${sendError}`) }}
      </p>
      <form class="public-agent-chat__form" @submit.prevent="submit(draft)">
        <textarea
          v-model="draft"
          class="public-agent-chat__input"
          rows="1"
          :placeholder="$t('publicAgentChat.placeholder')"
          :aria-label="$t('publicAgentChat.placeholder')"
          :maxlength="MAX_MESSAGE_LENGTH"
          @keydown.enter.exact.prevent="submit(draft)"
        />
        <button
          v-if="replying"
          type="button"
          class="public-agent-chat__send"
          @click="stop"
        >
          {{ $t('publicAgentChat.stop') }}
        </button>
        <button
          v-else
          type="submit"
          class="public-agent-chat__send"
          :disabled="sending || !draft.trim()"
        >
          {{ $t('publicAgentChat.send') }}
        </button>
      </form>
    </div>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { usePublicAgentChat } from '@baserow/modules/agents/composables/usePublicAgentChat'
import {
  CLOSE_MESSAGE_TYPE,
  DEFAULT_ACCENT_COLOR,
} from '@baserow/modules/agents/constants'
import { readableTextColor } from '@baserow/modules/agents/utils/channels'

definePageMeta({
  layout: false,
  middleware: ['settings'],
})

const MAX_MESSAGE_LENGTH = 10000
const route = useRoute()
const { t } = useI18n()
const slug = String(route.params.slug)
const embedded = computed(() => route.query.embedded === 'true')
const {
  info,
  state,
  messages,
  reply,
  replying,
  sending,
  sendError,
  passwordError,
  init,
  authorize,
  send,
  stop,
} = usePublicAgentChat(slug)
const password = ref('')
const draft = ref('')
const scroller = ref(null)

useHead(() => ({
  title: info.value?.title || t('publicAgentChat.pageTitle'),
  meta: [{ name: 'robots', content: 'noindex' }],
}))

const styleVariables = computed(() => {
  const color = (value) => (/^#[0-9a-f]{6}$/i.test(value || '') ? value : null)
  const accent = color(info.value?.accent_color) || DEFAULT_ACCENT_COLOR
  return {
    '--public-agent-chat-accent': accent,
    '--public-agent-chat-on-accent': readableTextColor(accent),
    ...(color(info.value?.background_color)
      ? { '--public-agent-chat-background': info.value.background_color }
      : {}),
  }
})

async function submit(text) {
  if (await send(text)) draft.value = ''
}

function close() {
  window.parent?.postMessage({ type: CLOSE_MESSAGE_TYPE }, '*')
}

function onKeydown(event) {
  if (embedded.value && event.key === 'Escape') close()
}

watch([messages, reply], async () => {
  await nextTick()
  if (scroller.value) scroller.value.scrollTop = scroller.value.scrollHeight
})

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  init()
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>
