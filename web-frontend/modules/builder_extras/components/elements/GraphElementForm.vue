<template>
  <form @submit.prevent @keydown.enter.prevent>
    <FormGroup
      :label="$t('graphElementForm.labels')"
      small-label
      required
      class="margin-bottom-2"
    >
      <InjectedFormulaInput
        v-model="values.labels"
        :placeholder="$t('graphElementForm.labelsPlaceholder')"
      />
      <template #helper>{{ $t('graphElementForm.labelsHelper') }}</template>
    </FormGroup>

    <div class="graph-element-form__series-title">
      {{ $t('graphElementForm.seriesList') }}
    </div>
    <div
      v-for="(series, index) in values.series"
      :key="series.uid"
      class="graph-element-form__series"
    >
      <div class="graph-element-form__series-header">
        <span>{{ $t('graphElementForm.series', { number: index + 1 }) }}</span>
        <ButtonIcon
          icon="iconoir-bin"
          :aria-label="$t('graphElementForm.removeSeries')"
          @click="removeSeries(index)"
        />
      </div>
      <FormGroup
        :label="$t('graphElementForm.seriesLabel')"
        small-label
        required
        class="margin-bottom-2"
      >
        <InjectedFormulaInput
          :model-value="series.label"
          :placeholder="$t('graphElementForm.seriesLabelPlaceholder')"
          @update:model-value="updateSeries(index, { label: $event })"
        />
      </FormGroup>
      <FormGroup
        :label="$t('graphElementForm.seriesValues')"
        small-label
        required
        class="margin-bottom-2"
      >
        <InjectedFormulaInput
          :model-value="series.values"
          :placeholder="$t('graphElementForm.seriesValuesPlaceholder')"
          @update:model-value="updateSeries(index, { values: $event })"
        />
        <template #helper>{{
          $t('graphElementForm.seriesValuesHelper')
        }}</template>
      </FormGroup>
      <FormGroup
        :label="$t('graphElementForm.chartType')"
        small-label
        required
        class="margin-bottom-2"
      >
        <Dropdown
          :model-value="series.chart_type"
          @update:model-value="updateSeries(index, { chart_type: $event })"
        >
          <DropdownItem
            v-for="chartType in chartTypes"
            :key="chartType.value"
            :name="chartType.name"
            :value="chartType.value"
          />
        </Dropdown>
      </FormGroup>
      <FormGroup
        :label="$t('graphElementForm.seriesColor')"
        small-label
        class="margin-bottom-2"
      >
        <ColorInput
          :model-value="series.color"
          :color-variables="colorVariables"
          small
          @update:model-value="updateSeries(index, { color: $event })"
        />
      </FormGroup>
    </div>

    <ButtonText icon="iconoir-plus" type="secondary" @click="addSeries">
      {{ $t('graphElementForm.addSeries') }}
    </ButtonText>
  </form>
</template>

<script>
import { useVuelidate } from '@vuelidate/core'
import elementForm from '@baserow/modules/builder/mixins/elementForm'
import InjectedFormulaInput from '@baserow/modules/core/components/formula/InjectedFormulaInput.vue'
import ColorInput from '@baserow/modules/core/components/ColorInput.vue'
import { uuid } from '@baserow/modules/core/utils/string'

export default {
  name: 'GraphElementForm',
  components: { InjectedFormulaInput, ColorInput },
  mixins: [elementForm],
  setup() {
    return { v$: useVuelidate() }
  },
  data() {
    return {
      allowedValues: ['labels', 'series'],
      values: {
        labels: {},
        series: [],
      },
    }
  },
  computed: {
    chartTypes() {
      return [
        { name: this.$t('graphElementForm.barChart'), value: 'BAR' },
        { name: this.$t('graphElementForm.lineChart'), value: 'LINE' },
      ]
    },
  },
  methods: {
    updateSeries(index, changes) {
      this.values.series = this.values.series.map((series, i) =>
        i === index ? { ...series, ...changes } : series
      )
    },
    addSeries() {
      this.values.series = [
        ...this.values.series,
        {
          uid: uuid(),
          label: {},
          values: {},
          color: this.values.series.length === 0 ? 'primary' : '',
          chart_type: 'BAR',
        },
      ]
    },
    removeSeries(index) {
      this.values.series = this.values.series.filter((_, i) => i !== index)
    },
  },
  validations() {
    return {
      values: {
        labels: {},
        series: {},
      },
    }
  },
}
</script>
