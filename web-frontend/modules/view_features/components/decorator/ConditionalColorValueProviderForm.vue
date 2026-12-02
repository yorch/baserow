<template>
  <div class="conditional-color-form">
    <div class="conditional-color-form__header">
      <div class="conditional-color-form__title">
        {{ $t('conditionalColorValueProviderForm.title') }}
      </div>
      <ButtonText
        v-if="!readOnly"
        icon="iconoir-plus"
        size="small"
        tag="a"
        @click="addColor()"
      >
        {{ $t('conditionalColorValueProviderForm.addColor') }}
      </ButtonText>
    </div>
    <div class="conditional-color-form__colors">
      <div
        v-for="color in colors"
        :key="color.id"
        v-sortable="{
          id: color.id,
          update: orderColors,
          handle: '[data-color-handle]',
          enabled: !readOnly && colors.length > 1,
        }"
        class="conditional-color-form__color"
      >
        <div class="conditional-color-form__color-header">
          <div
            v-if="!readOnly && colors.length > 1"
            class="conditional-color-form__handle"
            data-color-handle
          ></div>
          <a
            :ref="(element) => setSwatch(color.id, element)"
            class="conditional-color-form__swatch"
            :class="`background-color--${color.color}`"
            @click="openColorContext(color)"
          >
            <i class="iconoir-nav-arrow-down"></i>
          </a>
          <div class="conditional-color-form__color-actions">
            <ButtonIcon
              v-if="!readOnly && colors.length > 1"
              v-tooltip="$t('conditionalColorValueProviderForm.deleteColor')"
              tag="a"
              icon="iconoir-bin"
              @click="deleteColor(color.id)"
            ></ButtonIcon>
          </div>
        </div>
        <div class="conditional-color-form__conditions">
          <ViewFieldConditionsForm
            v-if="color.filters.length > 0"
            :filters="color.filters"
            :filter-groups="color.filter_groups"
            :filter-type="color.operator"
            :disable-filter="readOnly"
            :read-only="readOnly"
            :fields="fields"
            :view="view"
            :full-width="true"
            :sorted="true"
            variant="dark"
            :add-condition-string="
              $t('conditionalColorValueProviderForm.addCondition')
            "
            :add-condition-group-string="
              $t('conditionalColorValueProviderForm.addConditionGroup')
            "
            @add-filter="addFilter(color, $event)"
            @add-filter-group="addFilterGroup(color, $event)"
            @update-filter="updateFilter(color, $event)"
            @delete-filter="deleteFilter(color, $event)"
            @delete-filter-group="deleteFilterGroup(color, $event)"
            @update-filter-type="updateFilterType(color, $event)"
          ></ViewFieldConditionsForm>
          <div
            v-else
            class="conditional-color-form__always-applies"
            :class="{
              'conditional-color-form__always-applies--read-only': readOnly,
            }"
          >
            <div class="conditional-color-form__always-applies-title">
              {{
                $t('conditionalColorValueProviderForm.colorAlwaysApplyTitle')
              }}
            </div>
            <div
              v-if="!readOnly"
              class="conditional-color-form__always-applies-text"
            >
              {{ $t('conditionalColorValueProviderForm.colorAlwaysApply') }}
            </div>
          </div>
          <div
            v-if="!readOnly"
            class="conditional-color-form__condition-actions"
          >
            <ButtonText
              icon="iconoir-plus"
              size="small"
              tag="a"
              @click="addFilter(color, {})"
            >
              {{ $t('conditionalColorValueProviderForm.addCondition') }}
            </ButtonText>
            <ButtonText
              icon="iconoir-plus"
              size="small"
              tag="a"
              @click="addFilterGroup(color, {})"
            >
              {{ $t('conditionalColorValueProviderForm.addConditionGroup') }}
            </ButtonText>
          </div>
        </div>
      </div>
    </div>
    <ColorSelectContext
      ref="colorContext"
      @selected="updateColor(colorContextTarget, { color: $event })"
    ></ColorSelectContext>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import ColorSelectContext from '@baserow/modules/core/components/ColorSelectContext'
import ViewFieldConditionsForm from '@baserow/modules/database/components/view/ViewFieldConditionsForm'
import { clone } from '@baserow/modules/core/utils/object'
import { ConditionalColorValueProviderType } from '@baserow/modules/view_features/decoratorValueProviders'

const props = defineProps({
  options: { type: Object, required: true },
  database: { type: Object, required: true },
  view: { type: Object, required: true },
  table: { type: Object, required: true },
  fields: { type: Array, required: true },
  readOnly: { type: Boolean, required: true },
})

const emit = defineEmits(['update'])

const { $store, $registry } = useNuxtApp()

const colorContext = ref(null)
const colorContextTarget = ref(null)
const swatches = {}

/**
 * The colors of the configuration. The ones that come from a template could miss
 * the lists that are always there once the configuration was saved.
 */
const colors = computed(() =>
  (props.options.colors || []).map((color) => ({
    ...color,
    operator: color.operator || 'AND',
    filters: color.filters || [],
    filter_groups: color.filter_groups || [],
  }))
)

function setSwatch(colorId, element) {
  if (element) {
    swatches[colorId] = element
  } else {
    delete swatches[colorId]
  }
}

function openColorContext(color) {
  if (props.readOnly) {
    return
  }
  colorContextTarget.value = color.id
  colorContext.value.setActive(color.color)
  colorContext.value.toggle(swatches[color.id], 'bottom', 'left', 4)
}

/**
 * Emits the full configuration with the colors that result from changing a copy of
 * the current ones in the given function.
 */
function change(mutate) {
  const newColors = clone(colors.value)
  mutate(newColors)
  emit('update', { colors: newColors })
}

function changeColor(colorId, mutate) {
  change((newColors) => {
    const color = newColors.find(({ id }) => id === colorId)
    if (color) {
      mutate(color)
    }
  })
}

function focusFilter(filterId) {
  $store.dispatch('view/setFocusFilter', { view: props.view, filterId })
}

function updateColor(colorId, values) {
  changeColor(colorId, (color) => Object.assign(color, values))
}

function addColor() {
  change((newColors) => {
    const used = newColors.map(({ color }) => color)
    newColors.push(ConditionalColorValueProviderType.getDefaultColorConf(used))
  })
}

function deleteColor(colorId) {
  if (colors.value.length <= 1) {
    return
  }
  change((newColors) => {
    newColors.splice(
      newColors.findIndex(({ id }) => id === colorId),
      1
    )
  })
}

function orderColors(order) {
  change((newColors) => {
    const sorted = order
      .map((id) => newColors.find((color) => color.id === id))
      .filter(Boolean)
    newColors.splice(0, newColors.length, ...sorted)
  })
}

function addFilter(color, { filterGroupId = null } = {}) {
  const filter = ConditionalColorValueProviderType.getDefaultFilterConf(
    $registry,
    { fields: props.fields, filterGroupId }
  )
  if (filter.field === null) {
    return
  }
  changeColor(color.id, (newColor) => newColor.filters.push(filter))
  focusFilter(filter.id)
}

function addFilterGroup(color, { parentGroupId = null } = {}) {
  const group = ConditionalColorValueProviderType.getDefaultFilterGroupConf(
    null,
    parentGroupId
  )
  const filter = ConditionalColorValueProviderType.getDefaultFilterConf(
    $registry,
    { fields: props.fields, filterGroupId: group.id }
  )
  if (filter.field === null) {
    return
  }
  changeColor(color.id, (newColor) => {
    newColor.filter_groups.push(group)
    newColor.filters.push(filter)
  })
  focusFilter(filter.id)
}

function updateFilter(color, { filter, values }) {
  changeColor(color.id, (newColor) => {
    const existing = newColor.filters.find(({ id }) => id === filter.id)
    if (existing) {
      Object.assign(existing, values)
    }
  })
}

function deleteFilter(color, filter) {
  changeColor(color.id, (newColor) => {
    newColor.filters = newColor.filters.filter(({ id }) => id !== filter.id)
  })
}

/**
 * Deletes the group with all the groups nested in it, and the filters they contain.
 */
function deleteFilterGroup(color, { group }) {
  changeColor(color.id, (newColor) => {
    const removed = new Set([group.id])
    let found = true
    while (found) {
      found = false
      for (const { id, parent_group: parent } of newColor.filter_groups) {
        if (parent && removed.has(parent) && !removed.has(id)) {
          removed.add(id)
          found = true
        }
      }
    }
    newColor.filter_groups = newColor.filter_groups.filter(
      ({ id }) => !removed.has(id)
    )
    newColor.filters = newColor.filters.filter(
      ({ group: filterGroup }) => !removed.has(filterGroup)
    )
  })
}

function updateFilterType(color, { value, filterGroup }) {
  changeColor(color.id, (newColor) => {
    if (filterGroup === undefined) {
      newColor.operator = value
    } else {
      const existing = newColor.filter_groups.find(
        ({ id }) => id === filterGroup.id
      )
      if (existing) {
        existing.filter_type = value
      }
    }
  })
}
</script>
