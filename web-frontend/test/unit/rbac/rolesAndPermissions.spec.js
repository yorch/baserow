import { describe, expect, test } from 'vitest'
import {
  RolePermissionManagerType,
  isAllowedSomewhere,
} from '@baserow/modules/rbac/permissionManagerTypes'
import {
  RBAC_ROLE_TYPES,
  BuilderRoleType,
  NoRoleLowPriorityRoleType,
  RbacAdminRoleType,
  RbacMemberRoleType,
  ViewerRoleType,
} from '@baserow/modules/rbac/roleTypes'
import { filterRoles } from '@baserow/modules/rbac/utils/roles'
import { getTeamSubjectKey } from '@baserow/modules/rbac/utils/teamSubjects'
import {
  appendRoleAssignments,
  getNextPageSize,
  getRemainingCount,
  getRoleAssignmentPath,
} from '@baserow/modules/rbac/utils/subjectRoleAssignments'

const app = { $i18n: { t: (key) => key } }

describe('RolePermissionManagerType', () => {
  const manager = new RolePermissionManagerType({ app })
  const permissions = {
    'database.table.read': { default: true, exceptions: [3] },
    'database.table.update': { default: false, exceptions: [3, 4] },
    'workspace.create_team': { default: false, exceptions: [] },
    'workspace.read': { default: true, exceptions: [] },
  }

  test('is registered as the role manager', () => {
    expect(RolePermissionManagerType.getType()).toBe('role')
  })

  test('allows when the default allows and the object is no exception', () => {
    expect(
      manager.hasPermission(permissions, 'database.table.read', { id: 1 }, 1)
    ).toBe(true)
    expect(
      manager.hasPermission(permissions, 'database.table.read', { id: 3 }, 1)
    ).toBe(false)
  })

  test('allows when the default denies and the object is an exception', () => {
    expect(
      manager.hasPermission(permissions, 'database.table.update', { id: 4 }, 1)
    ).toBe(true)
    expect(
      manager.hasPermission(permissions, 'database.table.update', { id: 9 }, 1)
    ).toBe(false)
  })

  test('judges a check without a context by the default', () => {
    expect(manager.hasPermission(permissions, 'workspace.read', null, 1)).toBe(
      true
    )
    expect(
      manager.hasPermission(permissions, 'workspace.create_team', null, 1)
    ).toBe(false)
  })

  test('denies the operations it does not know', () => {
    expect(manager.hasPermission(permissions, 'unknown.op', { id: 1 }, 1)).toBe(
      false
    )
    expect(manager.hasPermission(null, 'workspace.read', null, 1)).toBe(false)
  })

  test('tells whether an operation is allowed somewhere', () => {
    expect(isAllowedSomewhere(permissions, 'database.table.read')).toBe(true)
    expect(isAllowedSomewhere(permissions, 'database.table.update')).toBe(true)
    expect(isAllowedSomewhere(permissions, 'workspace.create_team')).toBe(false)
    expect(isAllowedSomewhere(permissions, 'unknown.op')).toBe(false)
    expect(isAllowedSomewhere(null, 'unknown.op')).toBe(false)
  })
})

describe('role types', () => {
  test('every type has a distinct type and uid', () => {
    const types = RBAC_ROLE_TYPES.map((RoleType) => new RoleType({ app }))
    expect(new Set(types.map((t) => t.getType())).size).toBe(types.length)
    const uids = types.map((t) => t.getUid())
    expect(new Set(uids).size).toBe(types.length)
    expect(uids).toEqual(
      expect.arrayContaining([
        'ADMIN',
        'MEMBER',
        'BUILDER',
        'EDITOR',
        'COMMENTER',
        'VIEWER',
        'NO_ACCESS',
        'NO_ROLE_LOW_PRIORITY',
      ])
    )
  })

  test('replaces the member and the admin role of core', () => {
    expect(RbacAdminRoleType.getType()).toBe('admin')
    expect(RbacMemberRoleType.getType()).toBe('member')
    expect(new RbacMemberRoleType({ app }).isVisible()).toBe(false)
  })

  test('translates the names and descriptions', () => {
    const builder = new BuilderRoleType({ app })
    expect(builder.getName()).toBe('roles.builder.name')
    expect(builder.getDescription()).toBe('roles.builder.description')
    expect(builder.getIconClass()).toBe('iconoir-tools')
  })

  test('only the viewer is the default of the invitations', () => {
    const defaults = RBAC_ROLE_TYPES.map((RoleType) => new RoleType({ app }))
      .filter((type) => type.getIsDefaultForInvitations(1))
      .map((type) => type.getUid())
    expect(defaults).toEqual(['VIEWER'])
    expect(new ViewerRoleType({ app }).getIconClass()).toBe('iconoir-eye-empty')
  })

  test('limits where administrators, builders and the fallback apply', () => {
    expect(new RbacAdminRoleType({ app }).allowedScopeTypes).toEqual([
      'workspace',
      'application',
      'database_table',
    ])
    expect(new BuilderRoleType({ app }).allowedScopeTypes).not.toContain(
      'database_view'
    )
    const fallback = new NoRoleLowPriorityRoleType({ app })
    expect(fallback.allowedScopeTypes).toEqual(['workspace'])
    expect(fallback.allowedSubjectTypes).toEqual(['auth.User'])
    expect(fallback.getInvitationSubtitle()).toBe(
      'shareScope.pendingNoWorkspaceRole'
    )
  })
})

describe('filterRoles', () => {
  const roles = [
    {
      uid: 'ADMIN',
      isVisible: true,
      allowedScopeTypes: ['workspace', 'application'],
    },
    {
      uid: 'EDITOR',
      isVisible: true,
      allowedScopeTypes: null,
      allowedSubjectTypes: null,
    },
    { uid: 'MEMBER', isVisible: false },
    {
      uid: 'NO_ROLE_LOW_PRIORITY',
      isVisible: true,
      allowedScopeTypes: ['workspace'],
      allowedSubjectTypes: ['auth.User'],
    },
  ]

  test('drops the hidden roles', () => {
    expect(filterRoles(roles).map((r) => r.uid)).toEqual([
      'ADMIN',
      'EDITOR',
      'NO_ROLE_LOW_PRIORITY',
    ])
  })

  test('keeps the roles allowed on the scope type', () => {
    expect(
      filterRoles(roles, { scopeType: 'database_table' }).map((r) => r.uid)
    ).toEqual(['EDITOR'])
    expect(
      filterRoles(roles, { scopeType: 'workspace' }).map((r) => r.uid)
    ).toEqual(['ADMIN', 'EDITOR', 'NO_ROLE_LOW_PRIORITY'])
  })

  test('keeps the roles allowed for the subject type', () => {
    expect(
      filterRoles(roles, {
        scopeType: 'workspace',
        subjectType: 'baserow_enterprise.Team',
      }).map((r) => r.uid)
    ).toEqual(['ADMIN', 'EDITOR'])
  })

  test('copes with missing roles', () => {
    expect(filterRoles(undefined)).toEqual([])
  })
})

describe('utils', () => {
  test('builds the key of a subject', () => {
    expect(
      getTeamSubjectKey({ subject_type: 'auth.User', subject_id: 4 })
    ).toBe('auth.User:4')
  })

  test('appends pages of role assignments without duplicates', () => {
    const first = [{ scope_type: 'database_table', scope_id: 1 }]
    const page = [
      { scope_type: 'database_table', scope_id: 1 },
      { scope_type: 'application', scope_id: 1 },
    ]
    expect(appendRoleAssignments(first, page)).toHaveLength(2)
  })

  test('counts what is left to load', () => {
    expect(getRemainingCount(25, new Array(10))).toBe(15)
    expect(getRemainingCount(3, new Array(10))).toBe(0)
    expect(getNextPageSize(15)).toBe(10)
    expect(getNextPageSize(4)).toBe(4)
  })

  test('names where a role assignment lives', () => {
    expect(
      getRoleAssignmentPath({
        parents: [{ name: 'Database' }, { name: 'Table' }],
      })
    ).toBe('Database / Table')
    expect(getRoleAssignmentPath({ parents: [] })).toBe('')
  })
})
