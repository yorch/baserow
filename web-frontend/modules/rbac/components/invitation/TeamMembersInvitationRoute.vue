<template>
  <div class="team-members-route">
    <h2 class="box__title">{{ $t('teamMembersRoute.title') }}</h2>
    <Error :error="error" />
    <InviteInput
      ref="input"
      :workspace="workspace"
      :roles="[]"
      :options="options"
      :tabs="tabs"
      :email-disabled-reason="emailDisabledReason"
      :placeholder="$t('teamMembersRoute.placeholder')"
      :disabled="busy"
      @add="add"
    >
      <template #submit-label="{ count }">
        {{ $t('teamMembersRoute.add', { count }) }}
      </template>
      <CaptchaWidget
        ref="captchaWidget"
        class="margin-top-2"
        context="workspace_invitation"
        @token="onCaptchaToken"
      />
      <h3 class="invite-list__title">{{ $t('teamMembersRoute.members') }}</h3>
      <div v-if="loading" class="loading"></div>
      <ScopeAccessList
        v-else
        :items="items"
        :roles="[]"
        :workspace="workspace"
        :empty-title="$t('teamMembersRoute.emptyTitle')"
        :empty-description="$t('teamMembersRoute.emptyDescription')"
        @role-updated="remove"
      />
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
import TeamService from '@baserow/modules/rbac/services/team'
import {
  getOptionKey,
  loadSubjectOptions,
} from '@baserow/modules/rbac/utils/subjectOptions'

/**
 * Adds people and identities to a team and invites new people into it by email.
 * The members and the pending invitations are listed below with a button to take
 * them out of the team or to revoke the invitation. Everyone in the team gets the
 * role of the team, so no role is picked here.
 */
export default {
  name: 'TeamMembersInvitationRoute',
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
      members: [],
      invitations: [],
    }
  },
  computed: {
    team() {
      return this.target.team
    },
    tabs() {
      return this.subjectOptions.tabs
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
    memberKeys() {
      return new Set(this.members.map(getOptionKey))
    },
    options() {
      return [
        ...this.subjectOptions.options.map((option) =>
          this.memberKeys.has(option.key)
            ? {
                ...option,
                disabledReason: this.$t('teamMembersRoute.alreadyMember'),
                disabledHint: this.$t('teamMembersRoute.memberHint'),
              }
            : option
        ),
        ...this.invitations.map(({ email }) => ({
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
    items() {
      const canDelete = this.$hasPermission(
        'enterprise.teams.delete_subject',
        this.team,
        this.workspace.id
      )
      const members = this.members.map((member) => {
        const option = this.subjectOptions.byKey[getOptionKey(member)]
        return {
          key: getOptionKey(member),
          name: option?.name ?? `#${member.subject_id}`,
          subtitle: option?.subtitle ?? null,
          avatarComponent: option?.avatarComponent,
          subject: option?.subject,
          icon: 'iconoir-user',
          color: 'neutral',
          removeOnly: true,
          disabled: this.busy || !canDelete,
          member,
        }
      })
      const pending = this.invitations.map((invitation) => ({
        key: `invitation:${invitation.id}`,
        name: invitation.email,
        subtitle: this.$t('shareScope.invitePending'),
        icon: 'iconoir-mail',
        color: 'neutral',
        removeOnly: true,
        disabled: this.busy || !canDelete,
        invitation,
      }))
      return [...members, ...pending]
    },
  },
  async mounted() {
    await this.load()
  },
  methods: {
    async load() {
      this.loading = true
      const service = TeamService(this.$client)
      try {
        const [subjects, members, invitations] = await Promise.all([
          // Only the people and identities of the workspace can join a team.
          loadSubjectOptions(this, this.workspace, (type) => type.canJoinTeam),
          service.fetchAllSubjects(this.team.id),
          service.fetchInvitations(this.team.id),
        ])
        this.subjectOptions = subjects
        this.members = members.data
        this.invitations = invitations.data
      } catch (error) {
        notifyIf(error, 'team')
      } finally {
        this.loading = false
      }
    },
    async add(picks) {
      this.busy = true
      this.hideError()
      try {
        for (const pick of picks) {
          if (pick.type === 'email') {
            await this.sendInvitations([pick], null, () => {})
          } else {
            await TeamService(this.$client).createSubject(this.team.id, {
              subject_type: pick.type,
              subject_id: pick.id,
            })
          }
          this.$refs.input.remove(pick)
        }
        this.$refs.input.reset()
      } catch (error) {
        this.handleInvitationError(error)
      } finally {
        this.busy = false
        await this.load()
      }
    },
    async remove(item) {
      if (this.busy) {
        return
      }
      this.busy = true
      const service = TeamService(this.$client)
      try {
        if (item.invitation) {
          await service.deleteInvitation(this.team.id, item.invitation.id)
          this.$bus.$emit('invite-deleted', {
            ...item.invitation,
            workspace: this.workspace.id,
          })
        } else {
          await service.deleteSubject(this.team.id, item.member.id)
        }
      } catch (error) {
        notifyIf(error, 'team')
      } finally {
        this.busy = false
        await this.load()
      }
    },
  },
}
</script>
