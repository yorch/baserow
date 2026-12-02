<template>
  <div class="team-members-summary">
    <div v-if="sample.length > 0" class="team-members-summary__avatars">
      <component
        :is="avatarComponent"
        v-for="subject in sample"
        :key="subject.team_subject_id"
        :subject="{ name: subject.subject_label, user_type: subject.user_type }"
        size="small"
      />
    </div>
    <span class="team-members-summary__names" :title="names">
      {{ names }}
    </span>
    <a
      v-if="canManage"
      class="team-members-summary__manage"
      @click.prevent="$emit('manage-members', row)"
    >
      {{
        row.subject_count > 0
          ? $t('teamMembersSummary.manageMembers')
          : $t('teamMembersSummary.addMembers')
      }}
    </a>
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { useNuxtApp } from '#imports'

const props = defineProps({
  row: { type: Object, required: true },
  column: { type: Object, required: true },
})
defineEmits(['manage-members'])

const { $i18n, $registry, $hasPermission } = useNuxtApp()

const sample = computed(() => props.row.subject_sample || [])

const avatarComponent = computed(
  () => $registry.get('subject', 'auth.User').avatarComponent
)

const canManage = computed(() =>
  $hasPermission(
    'enterprise.teams.create_subject',
    props.column.additionalProps.workspace,
    props.column.additionalProps.workspace.id
  )
)

// "A and B", "A, B and N more" or a note that nobody is in the team yet.
const names = computed(() => {
  const labels = sample.value.map(({ subject_label: label }) => label)
  const hidden = props.row.subject_count - labels.length
  if (props.row.subject_count === 0) {
    return $i18n.t('teamMembersSummary.empty')
  }
  if (hidden > 0) {
    return $i18n.t('teamMembersSummary.listWithMore', {
      names: labels.join(', '),
      count: hidden,
    })
  }
  if (labels.length === 1) {
    return labels[0]
  }
  return $i18n.t('teamMembersSummary.list', {
    names: labels.slice(0, -1).join(', '),
    last: labels[labels.length - 1],
  })
})
</script>
