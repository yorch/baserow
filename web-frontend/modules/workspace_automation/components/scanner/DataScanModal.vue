<template>
  <Modal ref="modal">
    <h2 class="box__title">
      {{ scan ? $t('dataScanner.editScan') : $t('dataScanner.createScan') }}
    </h2>
    <Error :error="error" />
    <form class="data-scan-form" @submit.prevent="submit">
      <FormGroup
        :label="$t('dataScanner.nameLabel')"
        :error="errors.name"
        required
      >
        <FormInput
          v-model="values.name"
          :placeholder="$t('dataScanner.namePlaceholder')"
        />
        <template #error>{{ $t('error.requiredField') }}</template>
      </FormGroup>

      <FormGroup
        :label="$t('dataScanner.scanTypeLabel')"
        class="margin-top-2"
        required
      >
        <Dropdown v-model="values.scanType">
          <DropdownItem
            v-for="type in SCAN_TYPES"
            :key="type"
            :name="$t(SCAN_TYPE_LABELS[type])"
            :value="type"
          />
        </Dropdown>
      </FormGroup>

      <FormGroup
        v-if="values.scanType === 'pattern'"
        :label="$t('dataScanner.patternLabel')"
        :error="errors.pattern"
        class="margin-top-2"
        required
      >
        <FormInput
          v-model="values.pattern"
          :placeholder="$t('dataScanner.patternPlaceholder')"
        />
        <template #helper>{{ $t('dataScanner.patternHelp') }}</template>
        <template #error>{{ $t('error.requiredField') }}</template>
      </FormGroup>

      <FormGroup
        v-if="values.scanType === 'list_of_values'"
        :label="$t('dataScanner.listItemsLabel')"
        :error="errors.listItems"
        class="margin-top-2"
        required
      >
        <FormTextarea
          v-model="values.listItemsText"
          :placeholder="$t('dataScanner.listItemsPlaceholder')"
          :rows="6"
        />
        <template #helper>{{ $t('dataScanner.listItemsHelp') }}</template>
        <template #error>{{ $t('error.requiredField') }}</template>
      </FormGroup>

      <template v-if="values.scanType === 'list_table'">
        <FormGroup
          :label="$t('dataScanner.sourceTableLabel')"
          :error="errors.source"
          class="margin-top-2"
          required
        >
          <Dropdown
            :model-value="values.sourceWorkspaceId"
            :placeholder="$t('dataScanner.selectWorkspace')"
            @update:model-value="selectWorkspace"
          >
            <DropdownItem
              v-for="workspace in workspaces"
              :key="workspace.id"
              :name="workspace.name"
              :value="workspace.id"
            />
          </Dropdown>
          <Dropdown
            v-if="values.sourceWorkspaceId"
            v-model="values.sourceDatabaseId"
            class="margin-top-1"
            :placeholder="$t('dataScanner.selectDatabase')"
            @update:model-value="selectDatabase"
          >
            <DropdownItem
              v-for="database in structure"
              :key="database.id"
              :name="database.name"
              :value="database.id"
            />
          </Dropdown>
          <Dropdown
            v-if="values.sourceDatabaseId"
            v-model="values.sourceTableId"
            class="margin-top-1"
            :placeholder="$t('dataScanner.selectTable')"
            @update:model-value="values.sourceFieldId = null"
          >
            <DropdownItem
              v-for="table in tables"
              :key="table.id"
              :name="table.name"
              :value="table.id"
            />
          </Dropdown>
          <Dropdown
            v-if="values.sourceTableId && fields.length > 0"
            v-model="values.sourceFieldId"
            class="margin-top-1"
            :placeholder="$t('dataScanner.selectField')"
          >
            <DropdownItem
              v-for="field in fields"
              :key="field.id"
              :name="field.name"
              :value="field.id"
            />
          </Dropdown>
          <Alert
            v-else-if="values.sourceTableId"
            type="warning"
            class="margin-top-1"
          >
            {{ $t('dataScanner.noCompatibleFields') }}
          </Alert>
          <template #error>{{ $t('error.requiredField') }}</template>
        </FormGroup>
      </template>

      <FormGroup
        :label="$t('dataScanner.frequencyLabel')"
        class="margin-top-2"
        required
      >
        <Dropdown v-model="values.frequency">
          <DropdownItem
            v-for="frequency in FREQUENCIES"
            :key="frequency"
            :name="$t(FREQUENCY_LABELS[frequency])"
            :value="frequency"
          />
        </Dropdown>
        <Alert
          v-if="values.frequency === 'hourly'"
          type="warning"
          class="margin-top-1"
        >
          {{ $t('dataScanner.hourlyWarning') }}
        </Alert>
      </FormGroup>

      <FormGroup v-if="values.scanType !== 'list_table'" class="margin-top-2">
        <Checkbox v-model="values.wholeWords">
          {{ $t('dataScanner.wholeWordsLabel') }}
        </Checkbox>
        <template #helper>{{ $t('dataScanner.wholeWordsHelp') }}</template>
      </FormGroup>

      <FormGroup
        :label="$t('dataScanner.workspaceScopeLabel')"
        :error="errors.workspaces"
        class="margin-top-2"
      >
        <SwitchInput v-model="values.scanAllWorkspaces">
          {{ $t('dataScanner.scanAllWorkspaces') }}
        </SwitchInput>
        <template v-if="!values.scanAllWorkspaces">
          <div
            v-for="(workspaceId, index) in values.workspaceIds"
            :key="index"
            class="data-scan-form__workspace"
          >
            <Dropdown v-model="values.workspaceIds[index]">
              <DropdownItem
                v-for="workspace in workspaces"
                :key="workspace.id"
                :name="workspace.name"
                :value="workspace.id"
              />
            </Dropdown>
            <a
              class="data-scan-form__remove"
              @click="values.workspaceIds.splice(index, 1)"
            >
              <i class="iconoir-bin"></i>
            </a>
          </div>
          <ButtonText
            button-type="button"
            icon="iconoir-plus"
            @click="values.workspaceIds.push(null)"
          >
            {{ $t('dataScanner.addWorkspace') }}
          </ButtonText>
        </template>
        <template #error>{{ $t('dataScanner.workspacesRequired') }}</template>
      </FormGroup>

      <div class="actions">
        <div class="align-right">
          <Button type="primary" size="large" :loading="loading">
            {{ scan ? $t('action.save') : $t('dataScanner.createScan') }}
          </Button>
        </div>
      </div>
    </form>
  </Modal>
</template>

<script setup>
import { computed, reactive, ref } from 'vue'
import { useNuxtApp } from '#app'
import { fetchWorkspaceOptions } from '@baserow/modules/core/services/admin/workspaces'
import DataScannerService from '@baserow/modules/workspace_automation/services/dataScanner'
import {
  FREQUENCIES,
  FREQUENCY_LABELS,
  SCAN_TYPES,
  SCAN_TYPE_LABELS,
  buildScanPayload,
  getCompatibleFields,
  getEmptyScanValues,
  validateScanValues,
  valuesFromScan,
} from '@baserow/modules/workspace_automation/utils/dataScanner'
import { notifyIf } from '@baserow/modules/core/utils/error'

const emit = defineEmits(['saved'])
const { $client } = useNuxtApp()
const service = DataScannerService($client)

const modal = ref(null)
const scan = ref(null)
const values = reactive(getEmptyScanValues())
const errors = ref({})
const error = ref(null)
const loading = ref(false)
const workspaces = ref([])
const structure = ref([])

const tables = computed(
  () =>
    structure.value.find((database) => database.id === values.sourceDatabaseId)
      ?.tables || []
)
const fields = computed(() =>
  getCompatibleFields(
    tables.value.find((table) => table.id === values.sourceTableId)
  )
)

async function loadStructure(workspaceId) {
  structure.value = []
  if (!workspaceId) {
    return
  }
  try {
    const { data } = await service.getWorkspaceStructure(workspaceId)
    structure.value = data
  } catch (e) {
    notifyIf(e)
  }
}

function selectWorkspace(workspaceId) {
  values.sourceWorkspaceId = workspaceId
  values.sourceDatabaseId = null
  values.sourceTableId = null
  values.sourceFieldId = null
  return loadStructure(workspaceId)
}

function selectDatabase() {
  values.sourceTableId = null
  values.sourceFieldId = null
}

async function show(existing = null) {
  scan.value = existing
  errors.value = {}
  error.value = null
  Object.assign(
    values,
    existing ? valuesFromScan(existing) : getEmptyScanValues()
  )
  modal.value.show()
  try {
    const { data } = await fetchWorkspaceOptions($client, 1, '')
    workspaces.value = data.results
  } catch (e) {
    notifyIf(e)
  }
  await loadStructure(values.sourceWorkspaceId)
}

async function submit() {
  errors.value = validateScanValues(values)
  if (Object.keys(errors.value).length > 0) {
    return
  }
  loading.value = true
  error.value = null
  try {
    const payload = buildScanPayload(values)
    if (scan.value) {
      await service.updateScan(scan.value.id, payload)
    } else {
      await service.createScan(payload)
    }
    modal.value.hide()
    emit('saved')
  } catch (e) {
    notifyIf(e)
  } finally {
    loading.value = false
  }
}

defineExpose({ show })
</script>
