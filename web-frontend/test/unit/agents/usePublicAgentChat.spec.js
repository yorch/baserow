import { beforeEach, describe, expect, test, vi } from 'vitest'
import { defineComponent, h } from 'vue'
import { mount } from '@vue/test-utils'

const client = { get: vi.fn(), post: vi.fn() }
vi.mock('#app', async (importOriginal) => ({
  ...(await importOriginal()),
  useNuxtApp: () => ({ $client: client }),
}))

const { usePublicAgentChat } =
  await import('@baserow/modules/agents/composables/usePublicAgentChat')

const reply = (error, status = 401) =>
  Promise.reject({ response: { status, data: { error } } })

function setup(slug = 'chat-slug') {
  let chat
  mount(
    defineComponent({
      setup() {
        chat = usePublicAgentChat(slug)
        return () => h('div')
      },
    })
  )
  return chat
}

const info = (overrides = {}) => ({
  data: {
    title: 'Help',
    welcome_text: '',
    suggested_messages: [],
    password_protected: false,
    has_access: true,
    accent_color: '',
    background: 'gradient',
    background_color: '',
    ...overrides,
  },
})

beforeEach(() => {
  client.get.mockReset()
  client.post.mockReset()
  localStorage.clear()
})

describe('usePublicAgentChat', () => {
  test('a password protected chat asks for the password first', async () => {
    client.get.mockResolvedValueOnce(
      info({ password_protected: true, has_access: false })
    )
    const chat = setup()

    await chat.init()

    expect(chat.state.value).toBe('password')
  })

  test('a wrong password is reported and a right one unlocks the chat', async () => {
    client.get.mockResolvedValueOnce(
      info({ password_protected: true, has_access: false })
    )
    const chat = setup()
    await chat.init()

    client.post.mockImplementationOnce(() =>
      reply('ERROR_AGENT_PUBLIC_CHAT_WRONG_PASSWORD')
    )
    await chat.authorize('nope')
    expect(chat.passwordError.value).toBe('wrong')
    expect(chat.state.value).toBe('password')

    client.post.mockResolvedValueOnce({ data: { access_token: 'access' } })
    client.get.mockResolvedValueOnce(info({ password_protected: true }))
    await chat.authorize('right')
    expect(chat.state.value).toBe('ready')
    expect(
      JSON.parse(localStorage.getItem('baserow-agent-public-chat:chat-slug'))
    ).toEqual({ access: 'access', conversation: null })
  })

  test('an unknown chat is not found', async () => {
    client.get.mockImplementationOnce(() =>
      reply('ERROR_AGENT_CHANNEL_DOES_NOT_EXIST', 404)
    )
    const chat = setup()

    await chat.init()

    expect(chat.state.value).toBe('notFound')
  })

  test('the first message starts a conversation and keeps its token', async () => {
    client.get.mockResolvedValueOnce(info())
    const chat = setup()
    await chat.init()
    const finished = {
      id: 'm2',
      role: 'assistant',
      content: 'Hi!',
      status: 'completed',
    }
    client.post.mockResolvedValueOnce({
      data: {
        token: 'conversation-token',
        run_id: null,
        messages: [
          { id: 'm1', role: 'user', content: 'Hello', status: null },
          finished,
        ],
      },
    })

    expect(await chat.send('  Hello  ')).toBe(true)

    const [url, body, config] = client.post.mock.calls[0]
    expect(url).toBe('/agent/public-chat/chat-slug/conversations/')
    expect(body.content).toBe('Hello')
    expect(body.key).toMatch(/^[0-9a-f-]{32,128}$/)
    expect(config).toEqual({})
    expect(chat.messages.value.map(({ id }) => id)).toEqual(['m1', 'm2'])
    expect(
      JSON.parse(localStorage.getItem('baserow-agent-public-chat:chat-slug'))
        .conversation
    ).toBe('conversation-token')
  })

  test('a failed first message is retried with the same key', async () => {
    client.get.mockResolvedValueOnce(info())
    const chat = setup()
    await chat.init()
    client.post.mockImplementationOnce(() => reply('SOMETHING', 500))
    client.post.mockResolvedValueOnce({
      data: { token: 't', run_id: null, messages: [] },
    })

    expect(await chat.send('Hello')).toBe(false)
    expect(chat.sendError.value).toBe('failed')
    expect(await chat.send('Hello')).toBe(true)

    expect(client.post.mock.calls[0][1].key).toBe(
      client.post.mock.calls[1][1].key
    )
  })

  test('a busy agent is reported', async () => {
    client.get.mockResolvedValueOnce(info())
    const chat = setup()
    await chat.init()
    client.post.mockImplementationOnce(() => reply('ERROR_AGENT_BUSY', 429))

    await chat.send('Hello')

    expect(chat.sendError.value).toBe('busy')
  })

  test('a stored conversation is restored on load', async () => {
    localStorage.setItem(
      'baserow-agent-public-chat:chat-slug',
      JSON.stringify({ access: null, conversation: 'stored' })
    )
    client.get.mockResolvedValueOnce(info())
    client.get.mockResolvedValueOnce({
      data: {
        run_id: null,
        messages: [{ id: 'm1', role: 'user', content: 'Old', status: null }],
      },
    })
    const chat = setup()

    await chat.init()

    expect(chat.messages.value).toHaveLength(1)
    expect(client.get.mock.calls[1][1]).toEqual({
      headers: { 'Baserow-Agent-Chat-Authorization': 'JWT stored' },
    })
  })

  test('an unauthorized conversation forgets its token', async () => {
    localStorage.setItem(
      'baserow-agent-public-chat:chat-slug',
      JSON.stringify({ access: null, conversation: 'stale' })
    )
    client.get.mockResolvedValueOnce(info())
    client.get.mockImplementationOnce(() =>
      reply('ERROR_AGENT_PUBLIC_CHAT_UNAUTHORIZED')
    )
    client.get.mockResolvedValueOnce(info())
    const chat = setup()

    await chat.init()

    expect(chat.messages.value).toEqual([])
    expect(
      JSON.parse(localStorage.getItem('baserow-agent-public-chat:chat-slug'))
        .conversation
    ).toBeNull()
  })
})
