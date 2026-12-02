<template>
  <Modal ref="modal" @show="load">
    <h2 class="box__title">
      {{ $t('fieldPermissions.title', { name: field.name }) }}
    </h2>
    <p class="field-permissions__description">
      {{ $t('fieldPermissions.description') }}
    </p>
    <Error :error="error" />
    <div v-if="loading" class="loading"></div>
    <template v-else>
      <FormGroup :label="$t('fieldPermissions.roleLabel')">
        <Dropdown v-model="role">
          <DropdownItem
            v-for="item in roles"
            :key="item.value"
            :name="item.name"
            :value="item.value"
          />
        </Dropdown>
      </FormGroup>
      <div v-if="role === 'CUSTOM'" class="field-permissions__subjects">
        <div
          v-for="option in options"
          :key="`${option.subject_type}:${option.subject_id}`"
          class="field-permissions__subject"
        >
          <Checkbox
            :model-value="isSelected(option)"
            @update:model-value="toggle(option)"
          />
          <span class="field-permissions__subject-name">
            {{ option.name }}
            <small v-if="option.email">({{ option.email }})</small>
          </span>
        </div>
      </div>
      <FormGroup class="margin-top-2">
        <Checkbox v-model="allowInForms">
          {{ $t('fieldPermissions.allowInForms') }}
        </Checkbox>
      </FormGroup>
      <div class="actions">
        <Button type="primary" size="large" :loading="saving" @click="save">
          {{ $t('fieldPermissions.save') }}
        </Button>
      </div>
    </template>
  </Modal>
</template>

<script setup>
import { computed, ref } from 'vue'
import { useNuxtApp } from '#imports'
import FieldPermissionService from '@baserow/modules/access_security/services/fieldPermissions'
import { notifyIf } from '@baserow/modules/core/utils/error'

const props = defineProps({
  field: { type: Object, required: true },
})

const { $client } = useNuxtApp()
const { t } = useI18n()
const service = FieldPermissionService($client)

const modal = ref(null)
const loading = ref(false)
const saving = ref(false)
const error = ref(null)
const role = ref('EDITOR')
const allowInForms = ref(true)
const selected = ref([])
const options = ref([])

const roles = computed(() => [
  { value: 'EDITOR', name: t('fieldPermissions.roleEditor') },
  { value: 'BUILDER', name: t('fieldPermissions.roleBuilder') },
  { value: 'ADMIN', name: t('fieldPermissions.roleAdmin') },
  { value: 'CUSTOM', name: t('fieldPermissions.roleCustom') },
  { value: 'NOBODY', name: t('fieldPermissions.roleNobody') },
])

const key = (subject) => `${subject.subject_type}:${subject.subject_id}`
const isSelected = (option) => selected.value.includes(key(option))

function toggle(option) {
  selected.value = isSelected(option)
    ? selected.value.filter((k) => k !== key(option))
    : [...selected.value, key(option)]
}

async function load() {
  loading.value = true
  error.value = null
  try {
    const { data } = await service.get(props.field.id)
    role.value = data.role
    allowInForms.value = data.allow_in_forms
    selected.value = data.subjects.map(key)
    const subjects = await service.listSubjects(props.field.id)
    options.value = subjects.data.results
  } catch (e) {
    notifyIf(e, 'field')
  } finally {
    loading.value = false
  }
}

async function save() {
  saving.value = true
  error.value = null
  const values = { role: role.value, allow_in_forms: allowInForms.value }
  if (role.value === 'CUSTOM') {
    values.subjects = selected.value.map((k) => {
      const [subjectType, subjectId] = k.split(':')
      return { subject_type: subjectType, subject_id: parseInt(subjectId) }
    })
  }
  try {
    await service.update(props.field.id, values)
    modal.value.hide()
  } catch (e) {
    notifyIf(e, 'field')
  } finally {
    saving.value = false
  }
}

defineExpose({
  show: () => modal.value.show(),
  hide: () => modal.value.hide(),
})
</script>
