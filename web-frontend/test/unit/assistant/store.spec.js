import { beforeEach, describe, expect, test, vi } from 'vitest'
import { AssistantChatRunType } from '@baserow/modules/assistant/chatRunTypes'
import assistant from '@baserow/modules/assistant/store/assistant'
import { RUN_FINISHED } from '@baserow/modules/core/chatRuns/constants'

function makeStore(client = {}) {
  const state = assistant.state()
  const commit = (name, payload) => assistant.mutations[name](state, payload)
  const dispatched = []
  const context = {
    state,
    commit,
    dispatch: vi.fn((name, payload) => {
      dispatched.push([name, payload])
      return Promise.resolve()
    }),
    rootGetters: { 'workspace/getSelected': { id: 1 } },
  }
  return { state, context, dispatched, client }
}

describe('assistant store', () => {
  let ctx
  beforeEach(() => {
    ctx = makeStore()
  })

  test('creates and clears a chat', () => {
    assistant.actions.createChat(ctx.context)
    expect(ctx.state.currentChatId).toBeTruthy()
    assistant.actions.clearChat(ctx.context)
    expect(ctx.state.currentChatId).toBeNull()
    expect(ctx.state.messages).toEqual([])
  })

  test('cancel does nothing without a run and cancels the active one', async () => {
    await assistant.actions.cancelMessage(ctx.context)
    expect(ctx.dispatched).toHaveLength(0)
    ctx.state.activeRunId = 7
    await assistant.actions.cancelMessage(ctx.context)
    expect(ctx.dispatched[0]).toEqual(['chatRuns/cancelRun', 7])
  })

  test('feedback shows at once and reverts on failure', async () => {
    ctx.state.messages = [{ id: 5, type: 'ai/message', human_sentiment: null }]
    const self = {
      $client: {
        put: vi.fn().mockRejectedValue(new Error('boom')),
      },
    }
    await expect(
      assistant.actions.submitFeedback.call(self, ctx.context, {
        messageId: 5,
        sentiment: 'LIKE',
        feedback: null,
      })
    ).rejects.toThrow('boom')
    expect(ctx.state.messages[0].human_sentiment).toBeNull()

    self.$client.put = vi.fn().mockResolvedValue({ data: {} })
    await assistant.actions.submitFeedback.call(self, ctx.context, {
      messageId: 5,
      sentiment: 'LIKE',
      feedback: null,
    })
    expect(ctx.state.messages[0].human_sentiment).toBe('LIKE')
  })

  test('runFinished adds the saved answer and its title', () => {
    ctx.state.currentChatDbId = 3
    ctx.state.activeRunId = 9
    ctx.state.chats = [{ chat_id: 3, title: '' }]
    assistant.actions.runFinished(ctx.context, {
      follower: {
        chatId: 3,
        runId: 9,
        view: {
          status: 'completed',
          text: 'hi',
          message: { id: 11, type: 'ai/message', chat_title: 'Hello' },
        },
      },
    })
    expect(ctx.state.activeRunId).toBeNull()
    expect(ctx.state.messages.map((m) => m.id)).toEqual([11])
    expect(ctx.state.currentTitle).toBe('Hello')
    expect(ctx.state.chats[0].title).toBe('Hello')
  })

  test('runFinished shows a failed run without an answer', () => {
    ctx.state.currentChatDbId = 3
    assistant.actions.runFinished(ctx.context, {
      follower: {
        chatId: 3,
        runId: 9,
        view: { status: 'failed', text: '', errorCode: 'timeout', steps: [] },
      },
    })
    expect(ctx.state.messages[0]).toMatchObject({
      run_status: 'failed',
      error_code: 'timeout',
      can_submit_feedback: false,
    })
  })

  test('navigation is followed only by the origin tab with the panel open', () => {
    const location = { type: 'database-table' }
    assistant.actions.navigate(ctx.context, {
      location,
      originTabId: 'other',
    })
    expect(ctx.state.uiLocation).toBeNull()
  })
})

describe('AssistantChatRunType', () => {
  function makeType() {
    const dispatch = vi.fn()
    const type = new AssistantChatRunType({ app: { $store: { dispatch } } })
    return { type, dispatch }
  }

  test('forwards title events', () => {
    const { type, dispatch } = makeType()
    type.onEvent(
      { chatId: 3, view: {} },
      { kind: 'chat.title', data: { title: 'T' } },
      true
    )
    expect(dispatch).toHaveBeenCalledWith('assistant/updateChatTitle', {
      chatId: 3,
      title: 'T',
    })
  })

  test('does not navigate on replays or after a stop', () => {
    const { type, dispatch } = makeType()
    const event = {
      kind: 'navigation',
      data: { location: {}, origin_tab_id: 'x' },
    }
    type.onEvent({ chatId: 3, view: {} }, event, false)
    type.onEvent({ chatId: 3, view: { cancelRequested: true } }, event, true)
    expect(dispatch).not.toHaveBeenCalled()
    type.onEvent({ chatId: 3, view: {} }, event, true)
    expect(dispatch).toHaveBeenCalledWith('assistant/navigate', {
      location: {},
      originTabId: 'x',
    })
  })

  test('saves the answer when the run finishes', () => {
    const { type, dispatch } = makeType()
    const follower = { chatId: 3, view: {} }
    type.onEvent(follower, { kind: RUN_FINISHED }, true)
    expect(dispatch).toHaveBeenCalledWith('assistant/runFinished', { follower })
  })
})
