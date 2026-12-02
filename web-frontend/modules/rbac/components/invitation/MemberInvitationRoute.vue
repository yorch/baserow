<template>
  <div class="member-invitation-route">
    <h2 class="box__title">{{ $t('memberInvitationRoute.title') }}</h2>
    <Error :error="error" />
    <InviteInput
      ref="input"
      :workspace="workspace"
      :roles="inviteRoles"
      :options="options"
      :tabs="tabs"
      :email-disabled-reason="emailDisabledReason"
      :disabled="busy"
      @add="add"
    >
      <CaptchaWidget
        ref="captchaWidget"
        class="margin-top-2"
        context="workspace_invitation"
        @token="onCaptchaToken"
      />
      <h3 class="invite-list__title">
        {{ $t('shareScope.directAccess', { type: scopeLabel }) }}
      </h3>
      <div v-if="loading" class="loading"></div>
      <ScopeAccessList
        v-else
        :items="directItems"
        :roles="roles"
        :workspace="workspace"
        :empty-title="$t('shareScope.emptyTitle', { type: scopeLabel })"
        :empty-description="$t('shareScope.emptyDescription')"
        :role-heading="$t('shareScope.roleHeading')"
        @role-updated="updateRole"
      />
      <template v-if="!loading && inheritedItems.length > 0">
        <h3 class="invite-list__title">{{ $t('shareScope.alsoHasAccess') }}</h3>
        <ScopeAccessList
          :items="inheritedItems"
          :roles="roles"
          :workspace="workspace"
          :empty-title="
            $t('shareScope.noInheritedAccess', { type: scopeLabel })
          "
          :empty-description="''"
          :role-heading="$t('shareScope.roleHeading')"
        />
      </template>
    </InviteInput>
  </div>
</template>

<script>
import CaptchaWidget from '@baserow/modules/core/components/auth/CaptchaWidget'
import InviteInput from '@baserow/modules/core/components/invitation/InviteInput'
import ScopeAccessList from '@baserow/modules/core/components/invitation/ScopeAccessList'
import emailInvitations from '@baserow/modules/core/mixins/emailInvitations'
import error from '@baserow/modules/core/mixins/error'
import { notifyIf } from '@baserow/modules/core/utils/error'
import RoleAssignmentService from '@baserow/modules/rbac/services/roleAssignments'
import { filterRoles } from '@baserow/modules/rbac/utils/roles'
import {
  getOptionKey,
  loadSubjectOptions,
} from '@baserow/modules/rbac/utils/subjectOptions'

/**
 * Gives members, identities and teams a role on one application, table or view,
 * and invites new people by email with a role on it. The people who have a role
 * on the object itself can have it changed or taken away, the ones that only
 * have access through a role on a parent are listed below without a control, as
 * that role can't be changed from here.
 */
export default {
  name: 'MemberInvitationRoute',
  components: { CaptchaWidget, ScopeAccessList, InviteInput },
  mixins: [error, emailInvitations],
  props: {
    workspace: { type: Object, required: true },
    target: { type: Object, required: true },
    targetType: { type: Object, required: true },
  },
  data() {
    return {
      loading: true,
      busy: false,
      subjectOptions: { options: [], byKey: {}, tabs: [] },
      assignments: [],
      invitations: [],
      effectiveAccess: [],
    }
  },
  computed: {
    scopeId() {
      return this.target.scope.id
    },
    scopeType() {
      return this.target.scopeType
    },
    scopeLabel() {
      return this.targetType.getNavigationLabel(this.workspace, this.target)
    },
    // The roles an invited person can get, without the one that takes access away.
    inviteRoles() {
      return this.targetType.getRoles(this.workspace, this.target)
    },
    // The roles a person who already has one can be changed to.
    roles() {
      return filterRoles(this.workspace._.roles, {
        scopeType: this.scopeType,
        subjectType: 'auth.User',
      })
    },
    tabs() {
      return this.subjectOptions.tabs
    },
    canUpdate() {
      const operation = {
        application: 'application.update_role',
        database_table: 'database.table.update_role',
        database_view: 'database.table.view.update_role',
      }[this.scopeType]
      return this.$hasPermission(
        operation,
        this.target.scope,
        this.workspace.id
      )
    },
    canInviteByEmail() {
      return this.$hasPermission(
        'workspace.create_invitation',
        this.workspace,
        this.workspace.id
      )
    },
    emailDisabledReason() {
      return this.canInviteByEmail
        ? null
        : this.$t('shareScope.workspaceInvitationRequired')
    },
    ownUserId() {
      return this.$store.getters['auth/getUserId']
    },
    directKeys() {
      return new Set(this.assignments.map(getOptionKey))
    },
    adminKeys() {
      return new Set(
        this.effectiveAccess
          .filter(({ role }) => role === 'ADMIN')
          .map(getOptionKey)
      )
    },
    options() {
      const pending = new Set(this.invitations.map(({ email }) => email))
      return [
        ...this.subjectOptions.options.map((option) => {
          if (this.adminKeys.has(option.key)) {
            return {
              ...option,
              disabledReason: this.$t('shareScope.alreadyAdmin'),
              disabledHint: this.$t('shareScope.adminHint'),
            }
          }
          if (this.directKeys.has(option.key)) {
            return {
              ...option,
              disabledReason: this.$t('shareScope.alreadyAssigned'),
              disabledHint: this.$t('shareScope.assignedHint'),
            }
          }
          return option
        }),
        ...[...pending].map((email) => ({
          key: `invitation:${email}`,
          type: 'email',
          email,
          name: email,
          search: email,
          initials: '',
          icon: 'iconoir-mail',
          color: 'neutral',
          disabledReason: this.$t('shareScope.alreadyInvited'),
          disabledHint: this.$t('shareScope.invitedHint'),
        })),
      ]
    },
    directItems() {
      const assigned = this.assignments.map((assignment) => {
        const option = this.subjectOptions.byKey[getOptionKey(assignment)]
        const isSelf =
          assignment.subject_type === 'auth.User' &&
          assignment.subject_id === this.ownUserId
        return {
          key: getOptionKey(assignment),
          name: option?.name ?? `#${assignment.subject_id}`,
          subtitle: option?.subtitle ?? null,
          avatarComponent: option?.avatarComponent,
          subject: option?.subject,
          icon: 'iconoir-user',
          color: 'neutral',
          roleUid: assignment.role,
          roles: this.roles,
          disabled: this.busy || !this.canUpdate || isSelf,
          assignment,
        }
      })
      const pending = this.invitations.map((invitation) => ({
        key: `invitation:${invitation.id}`,
        name: invitation.email,
        subtitle: this.$t('shareScope.invitePending'),
        icon: 'iconoir-mail',
        color: 'neutral',
        roleUid: invitation.role,
        roles: this.roles,
        disabled: this.busy || !this.canUpdate,
        invitation,
      }))
      return [...assigned, ...pending]
    },
    inheritedItems() {
      return this.effectiveAccess
        .filter(
          (access) =>
            !(
              access.source_scope_type === this.scopeType &&
              access.source_scope_id === this.scopeId
            ) && !this.directKeys.has(getOptionKey(access))
        )
        .map((access) => {
          const option = this.subjectOptions.byKey[getOptionKey(access)]
          const isAdmin = access.role === 'ADMIN'
          return {
            key: `inherited:${getOptionKey(access)}`,
            name: option?.name ?? `#${access.subject_id}`,
            subtitle: this.$t('shareScope.inheritedFrom', {
              level: this.$t(
                `shareScope.scopeType_${access.source_scope_type}`
              ),
            }),
            avatarComponent: option?.avatarComponent,
            subject: option?.subject,
            icon: 'iconoir-user',
            color: 'neutral',
            roleUid: access.role,
            roles: [],
            disabled: true,
            helpText: isAdmin
              ? this.$t('shareScope.inheritedAdminHelpText')
              : null,
          }
        })
    },
  },
  async mounted() {
    await this.load()
  },
  methods: {
    async load() {
      this.loading = true
      const service = RoleAssignmentService(this.$client)
      const workspaceId = this.workspace.id
      try {
        const [subjects, assignments, invitations, access] = await Promise.all([
          loadSubjectOptions(this, this.workspace),
          service.getRoleAssignments(workspaceId, this.scopeId, this.scopeType),
          this.canInviteByEmail
            ? service.getScopedInvitations(
                workspaceId,
                this.scopeId,
                this.scopeType
              )
            : Promise.resolve({ data: [] }),
          service.getEffectiveAccess(workspaceId, this.scopeId, this.scopeType),
        ])
        this.subjectOptions = subjects
        this.assignments = assignments.data
        this.invitations = invitations.data
        this.effectiveAccess = access.data
      } catch (error) {
        notifyIf(error, 'workspace')
      } finally {
        this.loading = false
      }
    },
    async add(picks, roleUid) {
      this.busy = true
      this.hideError()
      try {
        for (const pick of picks) {
          if (pick.type === 'email') {
            await this.sendInvitations([pick], roleUid, () => {})
          } else {
            await RoleAssignmentService(this.$client).assignRole(
              pick.id,
              pick.type,
              this.workspace.id,
              this.scopeId,
              this.scopeType,
              roleUid
            )
          }
          this.$refs.input.remove(pick)
        }
        this.$refs.input.reset()
      } catch (error) {
        this.handleInvitationError(error)
      } finally {
        this.busy = false
        // Shows what was added, and what a failure left undone.
        await this.load()
      }
    },
    async updateRole(item, roleUid) {
      if (this.busy) {
        return
      }
      this.busy = true
      const service = RoleAssignmentService(this.$client)
      try {
        if (item.invitation) {
          if (roleUid === null) {
            await service.deleteScopedInvitation(item.invitation.id)
          } else {
            await service.updateScopedInvitation(item.invitation.id, roleUid)
          }
        } else {
          const { assignment } = item
          await service.assignRole(
            assignment.subject_id,
            assignment.subject_type,
            this.workspace.id,
            this.scopeId,
            this.scopeType,
            roleUid
          )
        }
      } catch (error) {
        notifyIf(error, 'workspace')
      } finally {
        this.busy = false
        await this.load()
      }
    },
  },
}
</script>
