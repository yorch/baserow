<template>
  <Context ref="context">
    <ul class="context__menu">
      <li v-if="canManageMembers" class="context__menu-item">
        <a
          class="context__menu-item-link"
          @click.prevent="emitAndHide('manage-members')"
        >
          <i class="context__menu-item-icon iconoir-community"></i>
          {{ $t('editTeamContext.manageMembers') }}
        </a>
      </li>
      <li v-if="canUpdate" class="context__menu-item">
        <a class="context__menu-item-link" @click.prevent="emitAndHide('edit')">
          <i class="context__menu-item-icon iconoir-edit-pencil"></i>
          {{ $t('editTeamContext.edit') }}
        </a>
      </li>
      <li
        v-if="canDelete"
        class="context__menu-item"
        :class="{
          'context__menu-item--with-separator': canUpdate || canManageMembers,
        }"
      >
        <a
          class="context__menu-item-link context__menu-item-link--delete"
          @click.prevent="emitAndHide('delete')"
        >
          <i class="context__menu-item-icon iconoir-bin"></i>
          {{ $t('editTeamContext.remove') }}
        </a>
      </li>
    </ul>
  </Context>
</template>

<script>
import context from '@baserow/modules/core/mixins/context'

export default {
  name: 'EditTeamContext',
  mixins: [context],
  props: {
    canManageMembers: { type: Boolean, required: true },
    canUpdate: { type: Boolean, required: true },
    canDelete: { type: Boolean, required: true },
  },
  emits: ['manage-members', 'edit', 'delete'],
  methods: {
    emitAndHide(event) {
      this.hide()
      this.$emit(event)
    },
  },
}
</script>
