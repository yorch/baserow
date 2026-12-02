<template>
  <Modal ref="modal">
    <h2 class="box__title">
      {{ $t('deleteTeamModal.title', { teamName: team.name }) }}
    </h2>
    <Error :error="error" />
    <p>{{ $t('deleteTeamModal.message') }}</p>
    <div class="actions">
      <div class="align-right">
        <Button type="secondary" size="large" @click="hide">
          {{ $t('action.cancel') }}
        </Button>
        <Button
          type="danger"
          size="large"
          :loading="loading"
          :disabled="loading"
          @click="remove"
        >
          {{ $t('deleteTeamModal.delete') }}
        </Button>
      </div>
    </div>
  </Modal>
</template>

<script>
import modal from '@baserow/modules/core/mixins/modal'
import error from '@baserow/modules/core/mixins/error'
import TeamService from '@baserow/modules/rbac/services/team'

/**
 * Asks before a team is deleted. The team is moved to the trash, so it can be
 * restored from there, but its members lose the role they got through it.
 */
export default {
  name: 'DeleteTeamModal',
  mixins: [modal, error],
  props: {
    team: { type: Object, required: true },
  },
  emits: ['deleted'],
  data() {
    return { loading: false }
  },
  methods: {
    async remove() {
      this.loading = true
      this.hideError()
      try {
        await TeamService(this.$client).delete(this.team.id)
        this.$emit('deleted', this.team)
        this.hide()
      } catch (error) {
        this.handleError(error, 'team')
      } finally {
        this.loading = false
      }
    },
  },
}
</script>
