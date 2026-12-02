import { describe, expect, test, vi } from 'vitest'
import MockAdapter from 'axios-mock-adapter'
import axios from 'axios'
import RoleAssignmentService from '@baserow/modules/rbac/services/roleAssignments'
import TeamService from '@baserow/modules/rbac/services/team'
import {
  ScopeInvitationTargetType,
  TeamInvitationTargetType,
  getRolePermissions,
} from '@baserow/modules/rbac/invitationTargetTypes'
import {
  ScopesInvitationDataType,
  TeamsInvitationDataType,
} from '@baserow/modules/rbac/invitationDataTypes'
import {
  MemberInvitationRouteType,
  TeamMembersInvitationRouteType,
} from '@baserow/modules/rbac/invitationRouteTypes'
import { TeamSubjectType } from '@baserow/modules/rbac/subjectTypes'
import { TeamsWorkspaceSettingsPageType } from '@baserow/modules/rbac/workspaceSettingsPageTypes'
import { RbacMembersPagePluginType } from '@baserow/modules/rbac/membersPagePluginTypes'
import { RbacPlugin } from '@baserow/modules/rbac/plugins'
import { registerRealtimeEvents } from '@baserow/modules/rbac/realtime'
import CrudTableColumn from '@baserow/modules/core/crudTable/crudTableColumn'

const t = (key, values) => (values ? `${key} ${JSON.stringify(values)}` : key)

function makeApp(extra = {}) {
  return {
    $i18n: { t },
    $t: t,
    $hasPermission: () => true,
    $bus: { $emit: vi.fn() },
    ...extra,
  }
}

const roles = [
  {
    uid: 'ADMIN',
    name: 'Admin',
    isVisible: true,
    allowedScopeTypes: ['workspace', 'application', 'database_table'],
  },
  { uid: 'EDITOR', name: 'Editor', isVisible: true },
  { uid: 'NO_ACCESS', name: 'No access', isVisible: true },
  {
    uid: 'BUILDER',
    name: 'Builder',
    isVisible: true,
    allowedScopeTypes: ['workspace', 'application', 'database_table'],
  },
]
const workspace = { id: 1, name: 'Acme', _: { roles } }

function withClient(app) {
  const client = axios.create()
  const adapter = new MockAdapter(client)
  app.$client = client
  return adapter
}

describe('services', () => {
  test('assigns a role and takes it away', async () => {
    const client = axios.create()
    const mock = new MockAdapter(client)
    mock.onPost('/role/1/').reply(200, {})
    const service = RoleAssignmentService(client)
    await service.assignRole(5, 'auth.User', 1, 9, 'database_table', 'EDITOR')
    await service.assignRole(5, 'auth.User', 1, 9, 'database_table', null)
    expect(JSON.parse(mock.history.post[0].data)).toEqual({
      subject_id: 5,
      subject_type: 'auth.User',
      role: 'EDITOR',
      scope_id: 9,
      scope_type: 'database_table',
    })
    expect(JSON.parse(mock.history.post[1].data).role).toBeNull()
  })

  test('pages through the roles of a subject', async () => {
    const client = axios.create()
    const mock = new MockAdapter(client)
    mock.onGet('/role/1/subject-role-assignments/').reply(200, { results: [] })
    await RoleAssignmentService(client).getSubjectRoleAssignments(
      1,
      'auth.User',
      5,
      { offset: 10 }
    )
    expect(mock.history.get[0].params).toEqual({
      subject_type: 'auth.User',
      subject_id: 5,
      offset: 10,
      limit: 10,
    })
  })

  test('sends the captcha token with a scoped invitation only when given', async () => {
    const client = axios.create()
    const mock = new MockAdapter(client)
    mock.onPost('/role/1/invitations/').reply(200, {})
    const service = RoleAssignmentService(client)
    await service.createScopedInvitation(1, {
      email: 'a@b.com',
      roleUid: 'VIEWER',
      scopeId: 2,
      scopeType: 'application',
    })
    await service.createScopedInvitation(1, {
      email: 'a@b.com',
      roleUid: 'VIEWER',
      scopeId: 2,
      scopeType: 'application',
      captchaToken: 'token',
    })
    expect(JSON.parse(mock.history.post[0].data).captcha_token).toBeUndefined()
    expect(JSON.parse(mock.history.post[1].data).captcha_token).toBe('token')
  })

  test('manages teams with PUT for updates', async () => {
    const client = axios.create()
    const mock = new MockAdapter(client)
    mock.onPut('/teams/3/').reply(200, {})
    mock.onDelete('/teams/3/').reply(204)
    mock.onPost('/teams/workspace/1/').reply(200, {})
    const service = TeamService(client)
    await service.update(3, { name: 'x', default_role: 'VIEWER' })
    await service.delete(3)
    await service.create(1, { name: 'y' })
    expect(mock.history.put).toHaveLength(1)
    expect(mock.history.delete).toHaveLength(1)
    expect(service.options.isPaginated).toBe(false)
  })
})

describe('ScopeInvitationTargetType', () => {
  const target = {
    type: 'scope',
    scopeType: 'database_table',
    scope: { id: 4, name: 'Customers' },
    parents: ['Sales'],
  }

  test('offers the roles of the scope without no access', () => {
    const type = new ScopeInvitationTargetType({ app: makeApp() })
    expect(type.getRoles(workspace, target).map((r) => r.uid)).toEqual([
      'ADMIN',
      'EDITOR',
      'BUILDER',
    ])
    const viewTarget = { ...target, scopeType: 'database_view' }
    expect(type.getRoles(workspace, viewTarget).map((r) => r.uid)).toEqual([
      'EDITOR',
    ])
  })

  test('titles the modal', () => {
    const type = new ScopeInvitationTargetType({ app: makeApp() })
    expect(type.getTitle(workspace, target)).toContain('Customers')
    expect(type.getSubtitle(workspace, target)).toBe('Acme / Sales')
  })

  test('has no links for views', () => {
    const type = new ScopeInvitationTargetType({ app: makeApp() })
    expect(type.supportsInvitationLinks(workspace, target)).toBe(true)
    expect(
      type.supportsInvitationLinks(workspace, {
        ...target,
        scopeType: 'database_view',
      })
    ).toBe(false)
  })

  test('sends a scoped invitation and tells the page about it', async () => {
    const app = makeApp()
    const adapter = withClient(app)
    adapter.onPost('/role/1/invitations/').reply(200, { invitation_id: 11 })
    const type = new ScopeInvitationTargetType({ app })
    const result = await type.sendInvitation(workspace, target, {
      email: 'a@b.com',
      permissions: 'EDITOR',
      captchaToken: '',
    })
    expect(result.invitation_id).toBe(11)
    expect(JSON.parse(adapter.history.post[0].data)).toEqual({
      email: 'a@b.com',
      role: 'EDITOR',
      scope_id: 4,
      scope_type: 'database_table',
    })
    expect(app.$bus.$emit).toHaveBeenCalledWith('invite-submitted', {
      id: 11,
      workspace: 1,
      email: 'a@b.com',
    })
  })

  test('manages the links when a role can be updated somewhere', () => {
    const type = new ScopeInvitationTargetType({ app: makeApp() })
    const withPermissions = (permissions) => ({
      ...workspace,
      _: { ...workspace._, permissions: [{ name: 'role', permissions }] },
    })
    expect(getRolePermissions(workspace)).toBeNull()
    expect(type.canManageInvitationLinks(workspace)).toBe(false)
    expect(
      type.canManageInvitationLinks(
        withPermissions({
          'application.update_role': { default: false, exceptions: [] },
        })
      )
    ).toBe(false)
    expect(
      type.canManageInvitationLinks(
        withPermissions({
          'database.table.update_role': { default: false, exceptions: [4] },
        })
      )
    ).toBe(true)
  })

  test('finds the target of an invitation link', () => {
    const type = new ScopeInvitationTargetType({ app: makeApp() })
    expect(
      type.getTargetFromInvitationLink(workspace, {
        scope_type: 'application',
        scope_id: 2,
      })
    ).toMatchObject({ type: 'scope', scopeType: 'application' })
    expect(
      type.getTargetFromInvitationLink(workspace, { scope_type: null })
    ).toBeNull()
  })
})

describe('TeamInvitationTargetType', () => {
  const team = { id: 8, name: 'Support', default_role: 'ADMIN' }
  const target = { type: 'team', team }

  test('has no roles to choose, as the team gives its own', () => {
    const type = new TeamInvitationTargetType({ app: makeApp() })
    expect(type.getRoles()).toEqual([])
    expect(type.getInvitationLinkRole(workspace, target).uid).toBe('ADMIN')
    expect(type.invitationLinkGrantsAdmin(workspace, target)).toBe(true)
    expect(
      type.invitationLinkGrantsAdmin(workspace, {
        type: 'team',
        team: { ...team, default_role: 'EDITOR' },
      })
    ).toBe(false)
  })

  test('supports links only with the permissions to create them', () => {
    const allowed = new TeamInvitationTargetType({ app: makeApp() })
    expect(allowed.supportsInvitationLinks(workspace)).toBe(true)
    const denied = new TeamInvitationTargetType({
      app: makeApp({
        $hasPermission: (operation) =>
          operation !== 'workspace.create_invitation_link',
      }),
    })
    expect(denied.supportsInvitationLinks(workspace)).toBe(false)
  })

  test('invites to the team', async () => {
    const app = makeApp()
    const adapter = withClient(app)
    adapter.onPost('/teams/8/invitations/').reply(200, { id: 3 })
    const type = new TeamInvitationTargetType({ app })
    await type.sendInvitation(workspace, target, {
      email: 'a@b.com',
      permissions: null,
      captchaToken: 'c',
    })
    expect(JSON.parse(adapter.history.post[0].data)).toEqual({
      email: 'a@b.com',
      captcha_token: 'c',
    })
    expect(app.$bus.$emit).toHaveBeenCalledWith('invite-submitted', {
      id: 3,
      workspace: 1,
      email: 'a@b.com',
    })
  })
})

describe('invitation data and routes', () => {
  test('names the scopes and teams of an invitation', () => {
    const app = makeApp()
    const scopes = new ScopesInvitationDataType({ app }).getTargets(workspace, {
      scopes: [
        {
          scope_type: 'database_table',
          scope_id: 4,
          name: 'Customers',
          role: 'EDITOR',
        },
      ],
    })
    expect(scopes).toHaveLength(1)
    expect(scopes[0].name).toBe('Customers')
    expect(scopes[0].description).toContain('Editor')
    const teams = new TeamsInvitationDataType({ app }).getTargets(workspace, {
      teams: [{ id: 1, name: 'Support' }],
    })
    expect(teams.map(({ name }) => name)).toEqual(['Support'])
    expect(
      new ScopesInvitationDataType({ app }).getTargets(workspace, {})
    ).toEqual([])
  })

  test('enables the routes for their own targets only', () => {
    const app = makeApp()
    const member = new MemberInvitationRouteType({ app })
    const teamMembers = new TeamMembersInvitationRouteType({ app })
    expect(member.isEnabled(workspace, { type: 'scope' })).toBe(true)
    expect(member.isEnabled(workspace, { type: 'team' })).toBe(false)
    expect(member.isEnabled(workspace, { type: 'workspace' })).toBe(false)
    expect(teamMembers.isEnabled(workspace, { type: 'team' })).toBe(true)
    expect(teamMembers.isEnabled(workspace, { type: 'scope' })).toBe(false)
    expect(member.getComponent()).toBeTruthy()
    expect(teamMembers.getComponent()).toBeTruthy()
  })
})

describe('TeamSubjectType', () => {
  test('describes itself', () => {
    const type = new TeamSubjectType({ app: makeApp() })
    expect(type.getType()).toBe('baserow_enterprise.Team')
    expect(type.holdsRolesDirectly).toBe(false)
    expect(type.iconClass).toBe('baserow-icon-team')
    expect(type.getKey({ id: 4 })).toBe('baserow_enterprise.Team:4')
    expect(type.getSubtitle({ subject_count: 3 })).toContain('3')
  })

  test('is only enabled for those who may list the teams', () => {
    const denied = new TeamSubjectType({
      app: makeApp({ $hasPermission: () => false }),
    })
    expect(denied.isEnabled(workspace)).toBe(false)
  })

  test('fetches the teams of the workspace', async () => {
    const app = makeApp()
    const adapter = withClient(app)
    adapter.onGet('/teams/workspace/1/').reply(200, [{ id: 1, name: 'A' }])
    const type = new TeamSubjectType({ app })
    expect(await type.fetchAssignableSubjects(workspace)).toEqual([
      { id: 1, name: 'A' },
    ])
  })
})

describe('settings page', () => {
  test('is a tab of the workspace settings', () => {
    const type = new TeamsWorkspaceSettingsPageType({ app: makeApp() })
    expect(type.getType()).toBe('teams')
    expect(type.getOrder()).toBe(30)
    expect(type.getRoute(workspace)).toEqual({
      name: 'settings-teams',
      params: { workspaceId: 1 },
    })
    expect(type.hasPermission(workspace)).toBe(true)
    const denied = new TeamsWorkspaceSettingsPageType({
      app: makeApp({ $hasPermission: () => false }),
    })
    expect(denied.hasPermission(workspace)).toBe(false)
  })
})

describe('members page plugin', () => {
  const plugin = new RbacMembersPagePluginType({ app: makeApp() })
  const baseColumns = () => [
    new CrudTableColumn('name', 'Name', {}),
    new CrudTableColumn('permissions', 'Role', {}, false, false, false, {
      roles: [],
      userId: 1,
    }),
    new CrudTableColumn('two_factor_auth', '2FA', {}),
    new CrudTableColumn(null, null, {}),
  ]

  test('adds the teams and the highest role before the 2FA column', () => {
    const columns = plugin.mutateMembersTableColumns(baseColumns(), {
      workspace,
    })
    expect(columns.map(({ key }) => key)).toEqual([
      'name',
      'permissions',
      'teams',
      'highest_role_uid',
      'two_factor_auth',
      null,
    ])
  })

  test('shows every role of the workspace in the role column', () => {
    const columns = plugin.mutateMembersTableColumns(baseColumns(), {
      workspace,
    })
    const role = columns.find(({ key }) => key === 'permissions')
    expect(role.additionalProps.roles.map((r) => r.uid)).toEqual([
      'ADMIN',
      'EDITOR',
      'NO_ACCESS',
      'BUILDER',
    ])
    expect(role.additionalProps.userId).toBe(1)
  })

  test('adds the highest role to the users of the admin', () => {
    const columns = plugin.mutateAdminUsersTableColumns(baseColumns(), {})
    expect(columns[columns.length - 1].key).toBe('highest_role_uid')
  })

  test('expands the members that have roles on objects', () => {
    const expansion = plugin.getRowExpansion({ workspace })
    expect(expansion.isExpandable({ role_assignment_count: 2 })).toBe(true)
    expect(expansion.isExpandable({ role_assignment_count: 0 })).toBe(false)
    expect(expansion.isExpandable({})).toBe(false)
    expect(expansion.getProps({ user_id: 7 })).toEqual({
      subjectType: 'auth.User',
      subjectId: 7,
    })
  })
})

describe('plugin context items', () => {
  const app = (allowed) =>
    makeApp({ $hasPermission: (operation) => allowed.includes(operation) })
  const application = { id: 1, type: 'database' }

  test('adds the application item for those who may read the roles', () => {
    expect(
      new RbacPlugin({
        app: app(['application.read_role']),
      }).getAdditionalApplicationContextComponents(workspace, application)
    ).toHaveLength(1)
    expect(
      new RbacPlugin({
        app: app([]),
      }).getAdditionalApplicationContextComponents(workspace, application)
    ).toEqual([])
  })

  test('adds the table item for the tables of databases only', () => {
    const plugin = new RbacPlugin({ app: app(['database.table.read_role']) })
    expect(
      plugin.getAdditionalApplicationChildContextComponents(
        workspace,
        application,
        { id: 3 }
      )
    ).toHaveLength(1)
    expect(
      plugin.getAdditionalApplicationChildContextComponents(
        workspace,
        { id: 1, type: 'builder' },
        { id: 3 }
      )
    ).toEqual([])
    expect(
      plugin.getAdditionalApplicationChildContextComponents(
        workspace,
        application,
        null
      )
    ).toEqual([])
  })

  test('adds the view item only for views with restricted access', () => {
    const plugin = new RbacPlugin({
      app: app(['database.table.view.read_role']),
    })
    expect(
      plugin.getAdditionalViewContextComponents(
        workspace,
        {},
        {
          id: 1,
          ownership_type: 'restricted',
        }
      )
    ).toHaveLength(1)
    expect(
      plugin.getAdditionalViewContextComponents(
        workspace,
        {},
        {
          id: 1,
          ownership_type: 'collaborative',
        }
      )
    ).toEqual([])
  })
})

describe('realtime', () => {
  test('fetches the permissions again and tells the user', async () => {
    const handlers = {}
    registerRealtimeEvents({
      registerEvent: (name, handler) => {
        handlers[name] = handler
      },
    })
    const target = { id: 1 }
    const store = {
      getters: { 'workspace/get': (id) => (id === 1 ? target : undefined) },
      dispatch: vi.fn(),
    }
    await handlers.permissions_updated({ store }, { workspace_id: 1 })
    expect(store.dispatch).toHaveBeenCalledWith(
      'workspace/forceFetchPermissions',
      target
    )
    expect(store.dispatch).toHaveBeenCalledWith(
      'toast/setPermissionsUpdated',
      true
    )
  })

  test('ignores the workspaces that are not loaded', async () => {
    const handlers = {}
    registerRealtimeEvents({
      registerEvent: (name, handler) => {
        handlers[name] = handler
      },
    })
    const store = {
      getters: { 'workspace/get': () => undefined },
      dispatch: vi.fn(),
    }
    await handlers.permissions_updated({ store }, { workspace_id: 99 })
    expect(store.dispatch).not.toHaveBeenCalled()
  })
})
