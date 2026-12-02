import { describe, expect, test, vi } from 'vitest'
import { useNuxtApp } from '#app'

import {
  getEmbedCode,
  getPublicChatLink,
  isColorValid,
  isPasswordValid,
  readableTextColor,
} from '@baserow/modules/agents/utils/channels'
import {
  agentRuleProblem,
  rolesOf,
  withAllCapabilities,
} from '@baserow/modules/agents/utils/agentPermissions'
import PublicAgentChatService from '@baserow/modules/agents/services/publicAgentChat'
import AgentPermissionService from '@baserow/modules/agents/services/agentPermissions'
import { registerRealtimeEvents } from '@baserow/modules/agents/realtime'

describe('channel utils', () => {
  test('the public link and the embed code trim the base url', () => {
    expect(getPublicChatLink('https://baserow.test/', 'abc-DEF_1')).toBe(
      'https://baserow.test/public/agent-chat/abc-DEF_1'
    )
    expect(getEmbedCode('https://api.test/', 'abc')).toBe(
      '<script src="https://api.test/api/agent/public-chat/abc/widget.js" async></script>'
    )
  })

  test('colors and passwords are validated like the server does', () => {
    expect(isColorValid('')).toBe(true)
    expect(isColorValid('#AABBCC')).toBe(true)
    expect(isColorValid('red')).toBe(false)
    expect(isColorValid('#abc')).toBe(false)
    expect(isPasswordValid('1234567', 8)).toBe(false)
    expect(isPasswordValid('12345678', 8)).toBe(true)
  })

  test('the text color follows the luminance of the accent', () => {
    expect(readableTextColor('#ffffff')).toBe('#000000')
    expect(readableTextColor('#ffeb3b')).toBe('#000000')
    expect(readableTextColor('#000000')).toBe('#ffffff')
    expect(readableTextColor('#1d4ed8')).toBe('#ffffff')
    expect(readableTextColor('nonsense')).toBe('#ffffff')
  })
})

describe('participation utils', () => {
  test('nobody can never approve', () => {
    expect(rolesOf('approve')).not.toContain('NOBODY')
    expect(rolesOf('continue')).toContain('NOBODY')
  })

  test('a custom rule needs at least one person', () => {
    expect(agentRuleProblem('CUSTOM', [])).toBe('noSubjects')
    expect(agentRuleProblem('CUSTOM', [{ subject_id: 1 }])).toBeNull()
    expect(agentRuleProblem('ADMIN', [])).toBeNull()
  })

  test('every capability is present', () => {
    const rules = withAllCapabilities({
      chat: { role: 'ADMIN', subjects: [] },
    })
    expect(Object.keys(rules)).toEqual(['chat', 'approve', 'continue'])
    expect(rules.chat.role).toBe('ADMIN')
    expect(rules.approve.subjects).toEqual([])
  })
})

describe('services', () => {
  const client = () => ({
    get: vi.fn().mockResolvedValue({}),
    post: vi.fn().mockResolvedValue({}),
    put: vi.fn().mockResolvedValue({}),
  })

  test('the visitor token is only sent when there is one', async () => {
    const http = client()
    const service = PublicAgentChatService(http)

    await service.getInfo('a/b', null)
    await service.send('slug', 'tok', 'uuid', 'hi')

    expect(http.get).toHaveBeenCalledWith('/agent/public-chat/a%2Fb/', {})
    expect(http.post).toHaveBeenCalledWith(
      '/agent/public-chat/slug/conversation/messages/',
      { uuid: 'uuid', content: 'hi' },
      { headers: { 'Baserow-Agent-Chat-Authorization': 'JWT tok' } }
    )
  })

  test('the participation service sends the people by id', async () => {
    const http = client()
    await AgentPermissionService(http).update(3, 'chat', 'CUSTOM', [
      { subject_type: 'auth.User', subject_id: 7 },
    ])

    expect(http.put).toHaveBeenCalledWith('/agent/3/permissions/chat/', {
      role: 'CUSTOM',
      subjects: [{ subject_type: 'auth.User', subject_id: 7 }],
    })
  })
})

describe('registration', () => {
  test('both channel types and both sections are registered', () => {
    const { $registry } = useNuxtApp()

    expect(
      $registry.getOrderedList('agentChannelType').map((type) => type.type)
    ).toEqual(expect.arrayContaining(['public_chat', 'website_widget']))
    const sections = $registry
      .getOrderedList('agentConfigurationSection')
      .map((type) => type.type)
    expect(sections).toEqual(
      expect.arrayContaining(['channels', 'permissions'])
    )
  })

  test('the widget type builds the embed code of a channel', () => {
    const { $registry } = useNuxtApp()
    const type = $registry.get('agentChannelType', 'website_widget')

    expect(type.getEmbedCode({ slug: 'abc' })).toContain(
      '/api/agent/public-chat/abc/widget.js'
    )
  })

  test('a permissions update fetches the permissions of a loaded workspace', async () => {
    const callbacks = {}
    registerRealtimeEvents({
      registerEvent: (type, callback) => (callbacks[type] = callback),
    })
    const workspace = { id: 1, _: { permissionsLoaded: true } }
    const store = {
      getters: { 'workspace/get': (id) => (id === 1 ? workspace : null) },
      dispatch: vi.fn().mockResolvedValue(),
    }

    await callbacks.permissions_updated({ store }, { workspace_id: 1 })
    await callbacks.permissions_updated({ store }, { workspace_id: 2 })

    expect(store.dispatch).toHaveBeenCalledTimes(1)
    expect(store.dispatch).toHaveBeenCalledWith(
      'workspace/forceFetchPermissions',
      workspace
    )
  })
})
