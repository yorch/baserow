import { describe, expect, test, vi } from 'vitest'

import {
  getFallbackSettingsRoute,
  IdentitiesWorkspaceSettingsPageType,
  MembersWorkspaceSettingsPageType,
} from '@baserow/modules/core/workspaceSettingsPageTypes'

describe('MembersWorkspaceSettingsPageType', () => {
  test('is only visible to who may list the workspace members', () => {
    const hasPermission = vi.fn().mockReturnValue(true)
    const pageType = new MembersWorkspaceSettingsPageType({
      app: { $hasPermission: hasPermission },
    })
    const workspace = { id: 42 }

    expect(pageType.hasPermission(workspace)).toBe(true)
    expect(hasPermission).toHaveBeenCalledWith(
      'workspace.list_workspace_users',
      workspace,
      workspace.id
    )

    hasPermission.mockReturnValue(false)
    expect(pageType.hasPermission(workspace)).toBe(false)
  })
})

describe('IdentitiesWorkspaceSettingsPageType', () => {
  test('is only visible when the permission is enabled', () => {
    const hasPermission = vi.fn().mockReturnValue(true)
    const pageType = new IdentitiesWorkspaceSettingsPageType({
      app: { $hasPermission: hasPermission },
    })
    const workspace = { id: 42 }

    expect(pageType.developmentStage).toBe('beta')
    expect(pageType.hasPermission(workspace)).toBe(true)
    expect(hasPermission).toHaveBeenCalledWith(
      'workspace.list_identities',
      workspace,
      workspace.id
    )

    hasPermission.mockReturnValue(false)
    expect(pageType.hasPermission(workspace)).toBe(false)
  })
})

describe('getFallbackSettingsRoute', () => {
  const members = { to: { name: 'settings-members' } }
  const identities = { to: { name: 'settings-identities' } }

  test.each([
    ['settings-members', null],
    ['settings-identities', null],
    ['settings-teams', members.to],
    ['settings', members.to],
  ])('route %s falls back to %o', (routeName, fallback) => {
    expect(getFallbackSettingsRoute([members, identities], routeName)).toBe(
      fallback
    )
  })

  test('has no fallback without pages', () => {
    expect(getFallbackSettingsRoute([], 'settings')).toBeNull()
  })
})
