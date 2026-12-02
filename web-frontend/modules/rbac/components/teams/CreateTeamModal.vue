<template>
  <Modal ref="modal">
    <h2 class="box__title">{{ $t('createTeamModal.title') }}</h2>
    <Error :error="error" />
    <ManageTeamForm
      ref="form"
      :workspace="workspace"
      :loading="loading"
      @submit="create"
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
  name: 'CreateTeamModal',
  components: { ManageTeamForm },
  mixins: [modal, error],
  props: {
    workspace: { type: Object, required: true },
  },
  emits: ['created'],
  data() {
    return { loading: false }
  },
  methods: {
    show(...args) {
      this.hideError()
      modal.methods.show.call(this, ...args)
      this.$nextTick(() => this.$refs.form?.focus())
    },
    async create(values) {
      this.loading = true
      this.hideError()
      try {
        const { data } = await TeamService(this.$client).create(
          this.workspace.id,
          values
        )
        this.$emit('created', data)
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
