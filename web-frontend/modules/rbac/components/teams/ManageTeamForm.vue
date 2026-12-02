<template>
  <form class="manage-team-form" @submit.prevent="submit">
    <p class="manage-team-form__subheading">
      {{ $t('manageTeamModals.subheading') }}
    </p>
    <FormGroup
      :label="$t('manageTeamForm.nameTitle')"
      required
      class="margin-bottom-2"
    >
      <FormInput ref="name" v-model="values.name" :maxlength="160" required />
    </FormGroup>
    <FormGroup
      :label="$t('manageTeamForm.roleTitle')"
      :helper-text="$t('manageTeamForm.roleHelpText')"
      required
      class="margin-bottom-2"
    >
      <WorkspaceRoleSelector
        v-model="values.default_role"
        :workspace="workspace"
        :roles="roles"
        :show-commercial-info="false"
        show-role-icons
      />
    </FormGroup>
    <div class="actions manage-team-form__actions">
      <Button type="secondary" button-type="button" @click="$emit('cancel')">
        {{ $t('action.cancel') }}
      </Button>
      <Button
        type="primary"
        button-type="submit"
        :loading="loading"
        :disabled="loading || !isValid"
      >
        {{ $t('manageTeamForm.submit') }}
      </Button>
    </div>
  </form>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import WorkspaceRoleSelector from '@baserow/modules/core/components/workspace/WorkspaceRoleSelector'
import { filterRoles } from '@baserow/modules/rbac/utils/roles'

const props = defineProps({
  workspace: { type: Object, required: true },
  team: { type: Object, default: null },
  loading: { type: Boolean, default: false },
})
const emit = defineEmits(['submit', 'cancel'])

const roles = computed(() =>
  filterRoles(props.workspace._.roles, {
    scopeType: 'workspace',
    subjectType: 'baserow_enterprise.Team',
  })
)

const values = reactive({
  name: props.team?.name ?? '',
  default_role: props.team?.default_role ?? 'NO_ACCESS',
})
const name = ref(null)

const isValid = computed(() => values.name.trim().length > 0)

function submit() {
  if (isValid.value) {
    emit('submit', {
      name: values.name.trim(),
      default_role: values.default_role,
    })
  }
}

function focus() {
  name.value?.focus()
}

defineExpose({ focus, values })
</script>
