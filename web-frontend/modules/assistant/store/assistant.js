import assistantService from '@baserow/modules/assistant/services/assistant'
import { ASSISTANT_RUN_TYPE } from '@baserow/modules/assistant/chatRunTypes'
import {
  buildUiContext,
  getTabId,
  readLastChat,
  writeLastChat,
  writePanelOpen,
} from '@baserow/modules/assistant/utils/assistant'
import { uuid } from '@baserow/modules/core/utils/string'

let draftCounter = 0

export const state = () => ({
  isPanelOpen: false,
  chats: [],
  loadingChats: false,
  chatsRequestId: 0,
  /** The client chosen uuid of the open chat, set before its first message. */
  currentChatId: null,
  /** The id of the open chat's runs, known once the server has the chat. */
  currentChatDbId: null,
  currentTitle: '',
  messages: [],
  loadingChat: false,
  activeRunId: null,
  /** A prompt chosen on the welcome screen, waiting in the input. */
  pendingPrompt: '',
  /** A navigation the panel has to follow. */
  uiLocation: null,
})

export const mutations = {
  SET_PANEL_OPEN(state, open) {
    state.isPanelOpen = open
  },
  SET_CHATS(state, chats) {
    state.chats = chats
  },
  SET_LOADING_CHATS(state, loading) {
    state.loadingChats = loading
  },
  SET_CHATS_REQUEST_ID(state, id) {
    state.chatsRequestId = id
  },
  SET_CURRENT_CHAT(state, { uuid, dbId = null, title = '' }) {
    state.currentChatId = uuid
    state.currentChatDbId = dbId
    state.currentTitle = title
  },
  SET_CURRENT_DB_ID(state, dbId) {
    state.currentChatDbId = dbId
  },
  SET_CURRENT_TITLE(state, title) {
    state.currentTitle = title
  },
  SET_MESSAGES(state, messages) {
    state.messages = messages
  },
  ADD_MESSAGE(state, message) {
    state.messages.push(message)
  },
  REPLACE_MESSAGE(state, { id, message }) {
    const index = state.messages.findIndex((item) => item.id === id)
    if (index === -1) state.messages.push(message)
    else state.messages.splice(index, 1, message)
  },
  REMOVE_MESSAGE(state, id) {
    state.messages = state.messages.filter((item) => item.id !== id)
  },
  UPDATE_MESSAGE(state, { id, values }) {
    const message = state.messages.find((item) => item.id === id)
    if (message) Object.assign(message, values)
  },
  SET_LOADING_CHAT(state, loading) {
    state.loadingChat = loading
  },
  SET_ACTIVE_RUN(state, runId) {
    state.activeRunId = runId
  },
  SET_PENDING_PROMPT(state, prompt) {
    state.pendingPrompt = prompt
  },
  SET_UI_LOCATION(state, location) {
    state.uiLocation = location
  },
  UPDATE_CHAT(state, { dbId, values }) {
    const chat = state.chats.find((item) => item.chat_id === dbId)
    if (chat) Object.assign(chat, values)
  },
  RESET(state) {
    Object.assign(state, {
      chats: [],
      loadingChats: false,
      currentChatId: null,
      currentChatDbId: null,
      currentTitle: '',
      messages: [],
      loadingChat: false,
      activeRunId: null,
      pendingPrompt: '',
      uiLocation: null,
    })
  },
}

function service(store) {
  return assistantService(store.$client)
}

export const actions = {
  setPanelOpen({ commit }, open) {
    commit('SET_PANEL_OPEN', open)
    writePanelOpen(open)
  },

  setPendingPrompt({ commit }, prompt) {
    commit('SET_PENDING_PROMPT', prompt)
  },

  async fetchChats({ commit, state }, workspaceId) {
    const requestId = state.chatsRequestId + 1
    commit('SET_CHATS_REQUEST_ID', requestId)
    commit('SET_LOADING_CHATS', true)
    try {
      const data = await service(this).fetchChats(workspaceId)
      if (requestId === state.chatsRequestId) commit('SET_CHATS', data.results)
    } finally {
      if (requestId === state.chatsRequestId) commit('SET_LOADING_CHATS', false)
    }
  },

  /** Starts an empty chat, which the server learns about with its first message. */
  createChat({ commit }) {
    commit('SET_CURRENT_CHAT', { uuid: uuid() })
    commit('SET_MESSAGES', [])
    commit('SET_ACTIVE_RUN', null)
  },

  clearChat({ commit, rootGetters }) {
    const workspace = rootGetters['workspace/getSelected']
    if (workspace?.id) writeLastChat(workspace.id, null)
    commit('SET_CURRENT_CHAT', { uuid: null })
    commit('SET_MESSAGES', [])
    commit('SET_ACTIVE_RUN', null)
  },

  /** Opens a chat, and follows its run when it is still being answered. */
  async selectChat({ commit, dispatch, rootGetters }, chatUuid) {
    commit('SET_LOADING_CHAT', true)
    try {
      const data = await service(this).fetchMessages(chatUuid)
      commit('SET_CURRENT_CHAT', {
        uuid: chatUuid,
        dbId: data.chat_id,
        title: data.chat_title,
      })
      commit('SET_MESSAGES', data.messages)
      const workspace = rootGetters['workspace/getSelected']
      if (workspace?.id) writeLastChat(workspace.id, chatUuid)
      await dispatch(
        'chatRuns/subscribeToChat',
        { runType: ASSISTANT_RUN_TYPE, chatId: data.chat_id },
        { root: true }
      )
      if (data.active_run) {
        commit('SET_ACTIVE_RUN', data.active_run.id)
        await dispatch(
          'chatRuns/follow',
          {
            runId: data.active_run.id,
            runType: ASSISTANT_RUN_TYPE,
            chatId: data.chat_id,
          },
          { root: true }
        )
      } else {
        commit('SET_ACTIVE_RUN', null)
        await dispatch('followUnsavedRun', data)
      }
    } finally {
      commit('SET_LOADING_CHAT', false)
    }
  },

  /** A run that ended without saving an answer still tells the user why. */
  followUnsavedRun({ commit }, data) {
    const run = data.latest_run
    if (!run || run.status === 'completed' || run.message) return
    const last = data.messages.at(-1)
    if (last?.id !== run.human_message_id) return
    commit('ADD_MESSAGE', unsavedAnswer(run, ''))
  },

  /** Reads the open chat again, after the realtime connection may have missed runs. */
  async refreshChat({ state, dispatch }, chatDbId) {
    if (state.currentChatId && state.currentChatDbId === chatDbId) {
      await dispatch('selectChat', state.currentChatId)
    }
  },

  async restoreOpenChat({ state, dispatch }, workspaceId) {
    if (state.currentChatId) return
    const last = readLastChat(workspaceId)
    if (!last) return
    try {
      await dispatch('selectChat', last)
    } catch {
      writeLastChat(workspaceId, null)
    }
  },

  /**
   * Saves a message and starts the run answering it. The message shows at once
   * and goes away again when the server refuses the run.
   */
  async sendMessage({ state, commit, dispatch }, { content }) {
    const uiContext = buildUiContext(this)
    if (!uiContext) return
    if (!state.currentChatId) dispatch('createChat')
    const chatUuid = state.currentChatId
    const draftId = `draft-${++draftCounter}`
    commit('ADD_MESSAGE', {
      id: draftId,
      type: 'human',
      content,
      draft: true,
      timestamp: new Date().toISOString(),
    })
    let data
    try {
      data = await service(this).sendMessage(chatUuid, {
        content,
        uiContext,
        tabId: getTabId(),
      })
    } catch (error) {
      commit('REMOVE_MESSAGE', draftId)
      throw error
    }
    if (state.currentChatId !== chatUuid) return
    commit('REPLACE_MESSAGE', { id: draftId, message: data.human_message })
    commit('SET_CURRENT_DB_ID', data.run.chat_id)
    commit('SET_ACTIVE_RUN', data.run.id)
    writeLastChat(uiContext.workspace.id, chatUuid)
    await dispatch(
      'chatRuns/subscribeToChat',
      { runType: ASSISTANT_RUN_TYPE, chatId: data.run.chat_id },
      { root: true }
    )
    await dispatch(
      'chatRuns/follow',
      {
        runId: data.run.id,
        runType: ASSISTANT_RUN_TYPE,
        chatId: data.run.chat_id,
        context: { chatUuid },
      },
      { root: true }
    )
  },

  /** Stops the answer in progress. The run keeps what it already did. */
  async cancelMessage({ state, dispatch }) {
    if (!state.activeRunId) return
    await dispatch('chatRuns/cancelRun', state.activeRunId, { root: true })
  },

  /** Saves the answer a run ended with, or tells why it has none. */
  runFinished({ state, commit }, { follower }) {
    if (follower.chatId !== state.currentChatDbId) return
    if (state.activeRunId === follower.runId) commit('SET_ACTIVE_RUN', null)
    const { view } = follower
    const message = view.message
    if (message?.id) {
      if (!state.messages.some((item) => item.id === message.id)) {
        commit('ADD_MESSAGE', message)
      }
      if (message.chat_title) {
        commit('SET_CURRENT_TITLE', message.chat_title)
        commit('UPDATE_CHAT', {
          dbId: follower.chatId,
          values: { title: message.chat_title },
        })
      }
    } else if (view.status !== 'completed' || view.text) {
      commit('ADD_MESSAGE', unsavedAnswer(follower, view.text))
    }
  },

  updateChatTitle({ state, commit }, { chatId, title }) {
    commit('UPDATE_CHAT', { dbId: chatId, values: { title } })
    if (chatId === state.currentChatDbId) commit('SET_CURRENT_TITLE', title)
  },

  /** Follows a navigation of the assistant, when this is the tab that asked. */
  navigate({ state, commit }, { location, originTabId }) {
    if (!state.isPanelOpen || originTabId !== getTabId()) return
    commit('SET_UI_LOCATION', location)
  },

  clearLocation({ commit }) {
    commit('SET_UI_LOCATION', null)
  },

  /** Rates an answer. The rating shows at once and reverts when it is refused. */
  async submitFeedback({ state, commit }, { messageId, sentiment, feedback }) {
    const message = state.messages.find((item) => item.id === messageId)
    const previous = message?.human_sentiment ?? null
    commit('UPDATE_MESSAGE', {
      id: messageId,
      values: { human_sentiment: sentiment },
    })
    try {
      await service(this).submitFeedback(messageId, sentiment, feedback)
    } catch (error) {
      commit('UPDATE_MESSAGE', {
        id: messageId,
        values: { human_sentiment: previous },
      })
      throw error
    }
  },

  reset({ commit }) {
    commit('RESET')
  },
}

/** An answer of a run that saved none, so it can't be rated. */
function unsavedAnswer(source, text) {
  const run = source.view ?? source
  return {
    id: `run-${source.runId ?? source.id}`,
    type: 'ai/message',
    content: text || '',
    steps: run.steps ?? [],
    run_status: run.status,
    error_code: run.errorCode ?? run.error_code ?? '',
    can_submit_feedback: false,
  }
}

export const getters = {
  isPanelOpen: (state) => state.isPanelOpen,
  chats: (state) => state.chats,
  isLoadingChats: (state) => state.loadingChats,
  isLoadingChat: (state) => state.loadingChat,
  currentChatId: (state) => state.currentChatId,
  currentTitle: (state) => state.currentTitle,
  messages: (state) => state.messages,
  activeRunId: (state) => state.activeRunId,
  pendingPrompt: (state) => state.pendingPrompt,
  uiLocation: (state) => state.uiLocation,
  /** The run being followed, while it lasts. */
  activeFollower(state, getters, rootState, rootGetters) {
    if (!state.activeRunId) return null
    const follower = rootGetters['chatRuns/getFollower'](state.activeRunId)
    return follower && !follower.finished ? follower : null
  },
}

export default { namespaced: true, state, mutations, actions, getters }
