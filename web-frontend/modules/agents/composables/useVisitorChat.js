import { computed, onBeforeUnmount, ref } from 'vue'
import { useNuxtApp } from '#app'
import PublicAgentChatService from '@baserow/modules/agents/services/publicAgentChat'
import {
  API_ERROR_CODE,
  STORAGE_PREFIX,
} from '@baserow/modules/agents/constants'
import {
  foldRunEvent,
  initialRunView,
} from '@baserow/modules/core/chatRuns/fold'
import {
  MAX_RECONNECT_ATTEMPTS,
  RUN_FINISHED,
  RUN_STATUS,
} from '@baserow/modules/core/chatRuns/constants'

const RECONNECT_DELAY_MS = 1000

/** @returns {string} A fresh random id for a message or a conversation. */
export function randomId() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID()
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  })
}

const errorCodeOf = (error) => error?.response?.data?.error

/**
 * Drives a visitor's conversation on a public chat page. Tokens are stored in
 * local storage under the chat slug so that reloading resumes the same
 * conversation, and a message whose delivery failed is retried under its original
 * id, which keeps the server from storing it twice.
 *
 * @param {string} slug Slug identifying the public chat.
 * @returns {object} Reactive page state plus the actions to change it.
 */
export function useVisitorChat(slug) {
  const { $client } = useNuxtApp()
  const service = PublicAgentChatService($client)
  const storageKey = `${STORAGE_PREFIX}${slug}`

  const info = ref(null)
  const state = ref('loading') // loading | password | ready | notFound | error
  const messages = ref([])
  const reply = ref('')
  const replying = ref(false)
  const sending = ref(false)
  const sendError = ref('')
  const passwordError = ref('')
  let tokens = { access: null, conversation: null }
  // Ids reused when a send is retried: the start key and the next message id.
  let pendingStart = null
  let pendingMessage = null
  let abort = null
  let destroyed = false

  const token = () => tokens.conversation || tokens.access

  function loadTokens() {
    try {
      const stored = JSON.parse(localStorage.getItem(storageKey) || '{}')
      tokens = {
        access: stored.access || null,
        conversation: stored.conversation || null,
      }
    } catch {
      tokens = { access: null, conversation: null }
    }
  }

  function saveTokens() {
    try {
      localStorage.setItem(storageKey, JSON.stringify(tokens))
    } catch {
      // The conversation then only lasts as long as the page is open.
    }
  }

  function resetTokens({ keepAccess = false } = {}) {
    tokens = { access: keepAccess ? tokens.access : null, conversation: null }
    saveTokens()
    messages.value = []
    reply.value = ''
    replying.value = false
  }

  function addMessages(added) {
    const known = new Set(messages.value.map(({ id }) => id))
    messages.value = [
      ...messages.value,
      ...added.filter(({ id }) => !known.has(id)),
    ]
  }

  /** Asks for the password again when the server stopped trusting the tokens. */
  function handleUnauthorized() {
    abort?.abort()
    resetTokens()
    state.value = info.value?.password_protected ? 'password' : 'ready'
    if (state.value === 'password') loadInfo()
  }

  async function loadInfo() {
    try {
      const { data } = await service.getInfo(slug, tokens.access)
      info.value = data
      state.value = data.has_access ? 'ready' : 'password'
      return true
    } catch (error) {
      state.value =
        errorCodeOf(error) === API_ERROR_CODE.NOT_FOUND ? 'notFound' : 'error'
      return false
    }
  }

  async function restoreConversation() {
    if (!tokens.conversation) return
    try {
      const { data } = await service.getConversation(slug, token())
      messages.value = data.messages
      if (data.run_id) follow(data.run_id)
    } catch (error) {
      const code = errorCodeOf(error)
      if (code === API_ERROR_CODE.UNAUTHORIZED) {
        resetTokens()
        await loadInfo()
      } else {
        // The conversation is gone: the visitor starts a new one.
        resetTokens({ keepAccess: true })
      }
    }
  }

  async function init() {
    loadTokens()
    state.value = 'loading'
    if (!(await loadInfo())) return
    if (state.value === 'ready') await restoreConversation()
  }

  async function authorize(password) {
    passwordError.value = ''
    try {
      const { data } = await service.authorize(slug, password)
      tokens = { access: data.access_token, conversation: null }
      saveTokens()
      await loadInfo()
    } catch (error) {
      passwordError.value =
        errorCodeOf(error) === API_ERROR_CODE.WRONG_PASSWORD
          ? 'wrong'
          : 'failed'
    }
  }

  /** Applies the records of a run to the reply being written. */
  async function follow(runId) {
    abort?.abort()
    const controller = new AbortController()
    abort = controller
    replying.value = true
    let view = initialRunView()
    let cursor = null
    let attempts = 0
    let finished = false

    const onRecord = (record) => {
      if (record.cursor) cursor = record.cursor
      if (record.kind === 'run.replay_unavailable') return
      view = foldRunEvent(view, record)
      reply.value = view.text
      if (record.kind === RUN_FINISHED) {
        finished = true
        if (record.data?.message) addMessages([record.data.message])
        reply.value = ''
        replying.value = false
      }
    }

    while (!finished && !controller.signal.aborted && !destroyed) {
      try {
        await service.stream(
          slug,
          token(),
          runId,
          cursor,
          onRecord,
          controller.signal
        )
        if (!finished) attempts++
      } catch (error) {
        if (controller.signal.aborted || error.cancelled) return
        if (errorCodeOf(error) === API_ERROR_CODE.UNAUTHORIZED) {
          handleUnauthorized()
          return
        }
        attempts++
      }
      if (finished) break
      if (attempts > MAX_RECONNECT_ATTEMPTS) {
        // Streaming does not work now: the saved conversation has the answer.
        await refreshConversation()
        return
      }
      await new Promise((resolve) =>
        setTimeout(resolve, RECONNECT_DELAY_MS * attempts)
      )
    }
    if (view.status === RUN_STATUS.CANCELLED && !finished)
      replying.value = false
  }

  async function refreshConversation() {
    try {
      const { data } = await service.getConversation(slug, token())
      messages.value = data.messages
      replying.value = !!data.run_id
      reply.value = ''
      if (data.run_id) {
        await new Promise((resolve) =>
          setTimeout(resolve, RECONNECT_DELAY_MS * 3)
        )
        if (!destroyed) await refreshConversation()
      }
    } catch (error) {
      if (errorCodeOf(error) === API_ERROR_CODE.UNAUTHORIZED)
        handleUnauthorized()
      replying.value = false
    }
  }

  /**
   * Sends the next message of the visitor, starting the conversation with the
   * first one.
   *
   * @param {string} content The text of the message.
   * @returns {Promise<boolean>} Whether the server took the message.
   */
  async function send(content) {
    const text = content.trim()
    if (!text || sending.value || replying.value) return false
    sending.value = true
    sendError.value = ''
    try {
      let data
      if (!tokens.conversation) {
        // The same key and text make a retry return the same conversation.
        if (!pendingStart || pendingStart.content !== text) {
          pendingStart = {
            key: randomId().replace(/-/g, '') + randomId().replace(/-/g, ''),
            content: text,
          }
        }
        ;({ data } = await service.start(slug, token(), pendingStart.key, text))
        tokens.conversation = data.token
        saveTokens()
        pendingStart = null
      } else {
        if (!pendingMessage || pendingMessage.content !== text) {
          pendingMessage = { uuid: randomId(), content: text }
        }
        ;({ data } = await service.send(
          slug,
          token(),
          pendingMessage.uuid,
          text
        ))
        pendingMessage = null
      }
      addMessages(data.messages)
      if (data.run_id) follow(data.run_id)
      return true
    } catch (error) {
      const code = errorCodeOf(error)
      if (code === API_ERROR_CODE.UNAUTHORIZED) handleUnauthorized()
      else if (code === API_ERROR_CODE.BUSY) sendError.value = 'busy'
      else if (code === API_ERROR_CODE.NOT_READY) sendError.value = 'notReady'
      else if (code === API_ERROR_CODE.RUN_IN_PROGRESS)
        sendError.value = 'inProgress'
      else sendError.value = 'failed'
      return false
    } finally {
      sending.value = false
    }
  }

  async function stop() {
    try {
      await service.stop(slug, token())
    } catch {
      // The reply ends by itself in that case.
    }
  }

  onBeforeUnmount(() => {
    destroyed = true
    abort?.abort()
  })

  return {
    info,
    state,
    messages,
    reply,
    replying,
    sending,
    sendError,
    passwordError,
    canWrite: computed(() => state.value === 'ready'),
    init,
    authorize,
    send,
    stop,
  }
}
