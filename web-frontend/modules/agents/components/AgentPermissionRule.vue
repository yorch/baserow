<template>
  <div class="agent-permission-rule">
    <div class="agent-permission-rule__header">
      <div class="agent-permission-rule__text">
        <span class="agent-permission-rule__name">{{
          $t(`agentPermissions.${capability}`)
        }}</span>
        <span class="agent-permission-rule__description">{{
          $t(`agentPermissions.${capability}Description`)
        }}</span>
      </div>
      <Dropdown
        class="agent-permission-rule__role"
        :model-value="role"
        :disabled="!editable || saving"
        @update:model-value="changeRole"
      >
        <DropdownItem
          v-for="option in rolesOf(capability)"
          :key="option"
          :name="$t(`agentPermissions.role_${option}`)"
          :value="option"
        />
      </Dropdown>
    </div>
    <div v-if="role === ROLE.CUSTOM" class="agent-permission-rule__people">
      <ul class="agent-permission-rule__subjects">
        <li
          v-for="subject in subjects"
          :key="subject.subject_id"
          class="agent-permission-rule__subject"
        >
          <span>{{ subject.subject.name || subject.subject.email }}</span>
          <ButtonIcon
            v-if="editable"
            icon="iconoir-cancel"
            :disabled="saving"
            :aria-label="$t('agentPermissions.remove')"
            @click="removeSubject(subject)"
          />
        </li>
      </ul>
      <p v-if="problem" class="agent-permission-rule__problem">
        {{ $t(`agentPermissions.${problem}`) }}
      </p>
      <div v-if="editable" class="agent-permission-rule__search">
        <FormInput
          v-model="search"
          :placeholder="$t('agentPermissions.searchPeople')"
          @update:model-value="searchSoon"
        />
        <ul v-if="options.length" class="agent-permission-rule__options">
          <li v-for="option in options" :key="option.subject_id">
            <button
              type="button"
              class="agent-permission-rule__option"
              :disabled="saving"
              @click="addSubject(option)"
            >
              {{ option.subject.name || option.subject.email }}
              <span class="agent-permission-rule__email">{{
                option.subject.email
              }}</span>
            </button>
          </li>
        </ul>
      </div>
    </div>
    <p v-if="error" class="agent-permission-rule__error">
      {{ $t(`agentPermissions.${error}`) }}
    </p>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import debounce from 'lodash/debounce'
import { ROLE } from '@baserow/modules/agents/constants'
import {
  agentRuleProblem,
  rolesOf,
} from '@baserow/modules/agents/utils/agentPermissions'

const props = defineProps({
  capability: { type: String, required: true },
  /** The rule as the server describes it: `role` and `subjects`. */
  rule: { type: Object, required: true },
  editable: Boolean,
  saving: Boolean,
  /** The key of the error the server answered with, or an empty string. */
  error: { type: String, default: '' },
  /** Looks up people a custom rule can name. */
  searchPeople: { type: Function, required: true },
})
const emit = defineEmits(['save'])

// A custom rule being built has no person yet and cannot be saved, so it is
// kept here until the first person is added.
const draftRole = ref(props.rule.role)
const role = computed(() => draftRole.value)
const subjects = computed(() => props.rule.subjects)
const search = ref('')
const options = ref([])
const problem = computed(() => agentRuleProblem(role.value, subjects.value))

watch(
  () => props.rule.role,
  (value) => (draftRole.value = value)
)

function changeRole(value) {
  draftRole.value = value
  if (value === ROLE.CUSTOM && !subjects.value.length) return
  emit('save', {
    role: value,
    subjects: value === ROLE.CUSTOM ? subjects.value : [],
  })
}

function addSubject(option) {
  emit('save', { role: ROLE.CUSTOM, subjects: [...subjects.value, option] })
  options.value = options.value.filter(
    ({ subject_id }) => subject_id !== option.subject_id
  )
}

function removeSubject(subject) {
  const remaining = subjects.value.filter(
    ({ subject_id }) => subject_id !== subject.subject_id
  )
  if (!remaining.length) return
  emit('save', { role: ROLE.CUSTOM, subjects: remaining })
}

let request = 0
async function lookUp() {
  const current = ++request
  try {
    const { data } = await props.searchPeople(
      search.value,
      subjects.value.map(({ subject_id }) => subject_id)
    )
    if (current === request) options.value = data.results ?? data
  } catch {
    if (current === request) options.value = []
  }
}
const searchSoon = debounce(lookUp, 300)
onBeforeUnmount(() => searchSoon.cancel())
</script>
