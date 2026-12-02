<template>
  <Modal ref="modal">
    <h2 class="box__title">
      {{ $t('updateTeamModal.title', { teamName: team.name }) }}
    </h2>
    <Error :error="error" />
    <ManageTeamForm
      ref="form"
      :workspace="workspace"
      :team="team"
      :loading="loading"
      @submit="update"
      @cancel="hide"
    />
  </Modal>
</template>

<script>
import modal from '@baserow/modules/core/mixins/modal'
import error from '@baserow/modules/core/mixins/error'
import { ResponseErrorMessage } from '@baserow/modules/core/plugins/clientHandler'
import TeamService from '@baserow/modules/rbac/services/team'
import ManageTeamForm from '@baserow/modules/rbac/components/teams/ManageTeamForm'

export default {
  name: 'UpdateTeamModal',
  components: { ManageTeamForm },
  mixins: [modal, error],
  props: {
    workspace: { type: Object, required: true },
    team: { type: Object, required: true },
  },
  emits: ['updated'],
  data() {
    return { loading: false }
  },
  methods: {
    show(...args) {
      this.hideError()
      modal.methods.show.call(this, ...args)
      this.$nextTick(() => this.$refs.form?.focus())
    },
    async update(values) {
      this.loading = true
      this.hideError()
      try {
        // The default role is always sent, as leaving it out resets it.
        const { data } = await TeamService(this.$client).update(
          this.team.id,
          values
        )
        this.$emit('updated', data)
        this.hide()
      } catch (error) {
        this.handleError(error, 'team', {
          ERROR_TEAM_NAME_NOT_UNIQUE: new ResponseErrorMessage(
            this.$t('manageTeamForm.nameConflictTitle'),
            this.$t('manageTeamForm.nameConflictMessage')
          ),
        })
      } finally {
        this.loading = false
      }
    },
  },
}
</script>
