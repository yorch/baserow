<template>
  <form @submit.prevent>
    <div class="separator"></div>
    <FormSection
      :title="$t('groupedAggregateRowsDataSourceForm.data')"
      class="margin-bottom-2"
    >
      <DashboardTableSelector
        v-model="computedTableId"
        :databases="databases"
        :data-source="{ ...dataSource, filters: values.filters }"
        :store-prefix="storePrefix"
        :error="fieldHasErrors('table_id')"
      />
      <FormGroup
        v-if="values.table_id && !fieldHasErrors('table_id')"
        :label="$t('groupedAggregateRowsDataSourceForm.viewFieldLabel')"
        class="margin-bottom-2"
        small-label
        horizontal
        horizontal-narrow
      >
        <Dropdown
          v-model="values.view_id"
          :show-search="false"
          fixed-items
          :disabled="fieldsLoading"
        >
          <DropdownItem
            :name="$t('groupedAggregateRowsDataSourceForm.notSelected')"
            :value="null"
          />
          <DropdownItem
            v-for="view in tableViews"
            :key="view.id"
            :name="view.name"
            :value="view.id"
          />
        </Dropdown>
      </FormGroup>
    </FormSection>

    <template v-if="values.table_id && !fieldHasErrors('table_id')">
      <FormSection
        :title="$t('groupedAggregateRowsDataSourceForm.series')"
        class="margin-bottom-2"
      >
        <AggregationSeriesForm
          v-for="(series, index) in values.aggregation_series"
          :key="series.id || `new-${index}`"
          :series="series"
          :fields="tableFields"
          :config="getSeriesConfig(series)"
          :chart-types="chartTypes"
          :disabled="fieldsLoading"
          @update="updateSeries(index, $event)"
          @update-config="$emit('series-config-changed', series, $event)"
          @delete="deleteSeries(index)"
        />
        <ButtonText icon="iconoir-plus" @click="addSeries">
          {{ $t('groupedAggregateRowsDataSourceForm.addSeries') }}
        </ButtonText>
      </FormSection>

      <AggregationGroupByForm
        :group-by="groupBy"
        :fields="tableFields"
        :bucket-limit="values.bucket_limit"
        :disabled="fieldsLoading"
        @update="updateGroupBy"
        @update-bucket-limit="values.bucket_limit = $event"
      />

      <AggregationSortByForm
        :sort="values.aggregation_sorts[0] || null"
        :series="values.aggregation_series"
        :group-by="groupBy"
        :fields="tableFields"
        @update="updateSort"
      />

      <DashboardServiceRefinementForms
        v-if="showOwnFilters && !fieldsLoading"
        :small="small"
        :values="values"
        :table-fields="tableFields"
        :widget="widget"
        :dashboard="dashboard"
        :store-prefix="storePrefix"
        show-filter
      />
    </template>
  </form>
</template>

<script>
import _ from 'lodash'
import { computed } from 'vue'
import { useVuelidate } from '@vuelidate/core'
import { required } from '@vuelidate/validators'
import form from '@baserow/modules/core/mixins/form'
import { clone } from '@baserow/modules/core/utils/object'
import tableFields from '@baserow/modules/database/mixins/tableFields'
import serviceFiltersSync from '@baserow/modules/integrations/localBaserow/mixins/serviceFiltersSync'
import DashboardTableSelector from '@baserow/modules/dashboard/components/data_source/DashboardTableSelector'
import DashboardServiceRefinementForms from '@baserow/modules/dashboard/components/data_source/DashboardServiceRefinementForms'
import AggregationSeriesForm from '@baserow/modules/dashboard_charts/components/data_source/AggregationSeriesForm'
import AggregationGroupByForm from '@baserow/modules/dashboard_charts/components/data_source/AggregationGroupByForm'
import AggregationSortByForm from '@baserow/modules/dashboard_charts/components/data_source/AggregationSortByForm'

// The values copied into the open form when they change elsewhere, like the ids
// of the series the backend gave to the ones that were just added.
const SYNCED_VALUES = [
  'table_id',
  'view_id',
  'bucket_limit',
  'aggregation_series',
  'aggregation_group_bys',
  'aggregation_sorts',
]

export default {
  name: 'GroupedAggregateRowsDataSourceForm',
  components: {
    DashboardTableSelector,
    DashboardServiceRefinementForms,
    AggregationSeriesForm,
    AggregationGroupByForm,
    AggregationSortByForm,
  },
  mixins: [form, tableFields, serviceFiltersSync],
  provide() {
    return {
      serviceFilterTarget: computed(() => ({
        kind: 'dashboard_data_source',
        id: this.dataSource.id,
      })),
    }
  },
  props: {
    showOwnFilters: { type: Boolean, default: true },
    small: { type: Boolean, default: true },
    dashboard: { type: Object, required: true },
    widget: { type: Object, required: true },
    dataSource: { type: Object, required: true },
    storePrefix: { type: String, required: false, default: '' },
    /** The chart types a series of the widget can be drawn with. */
    chartTypes: { type: Array, required: true },
  },
  emits: ['values-changed', 'series-config-changed'],
  setup() {
    return { v$: useVuelidate({ $lazy: true }) }
  },
  data() {
    return {
      allowedValues: [
        'table_id',
        'view_id',
        'bucket_limit',
        'aggregation_series',
        'aggregation_group_bys',
        'aggregation_sorts',
        'filters',
        'filter_groups',
        'filter_type',
      ],
      values: {
        table_id: null,
        view_id: null,
        bucket_limit: null,
        aggregation_series: [],
        aggregation_group_bys: [],
        aggregation_sorts: [],
        filters: [],
        filter_groups: [],
        filter_type: 'AND',
      },
      skipFirstValuesEmit: true,
    }
  },
  computed: {
    computedTableId: {
      get() {
        return this.v$.values.table_id.$model
      },
      set(tableId) {
        if (tableId !== this.v$.values.table_id.$model) {
          this.v$.values.table_id.$model = tableId
          this.values.view_id = null
          this.values.filters = []
          this.values.filter_groups = []
          this.values.aggregation_series = []
          this.values.aggregation_group_bys = []
          this.values.aggregation_sorts = []
        }
      },
    },
    integration() {
      return this.$store.getters[
        `${this.storePrefix}dashboardApplication/getIntegrationById`
      ](this.dataSource.integration_id)
    },
    databases() {
      return this.integration?.context_data?.databases || []
    },
    databaseSelected() {
      return this.databases.find((database) =>
        database.tables.some((table) => table.id === this.values.table_id)
      )
    },
    tableViews() {
      return (
        this.databaseSelected?.views.filter(
          (view) => view.table_id === this.values.table_id
        ) || []
      )
    },
    groupBy() {
      return this.values.aggregation_group_bys[0] || null
    },
  },
  watch: {
    'dataSource.id': {
      async handler() {
        this.setEmitValues(false)
        await this.reset(true)
        await this.$nextTick()
        this.setEmitValues(true)
      },
    },
    dataSource: {
      handler(dataSource, previous) {
        if (dataSource !== previous) {
          return
        }
        const keys = SYNCED_VALUES.filter(
          (key) =>
            key in dataSource && !_.isEqual(this.values[key], dataSource[key])
        )
        if (!keys.length) {
          return
        }
        // These values match what is saved, there is nothing to emit.
        this.skipFirstValuesEmit = true
        keys.forEach((key) => {
          this.values[key] = clone(dataSource[key])
        })
      },
      deep: true,
    },
  },
  validations() {
    return {
      values: {
        table_id: {
          required,
          isValidTableId: (value) =>
            this.databases.some((database) =>
              database.tables.some((table) => table.id === value)
            ),
        },
      },
    }
  },
  methods: {
    getServiceFiltersSource() {
      return this.dataSource
    },
    /* Overrides the method in the tableFields mixin */
    getTableId() {
      return this.values.table_id
    },
    getSeriesConfig(series) {
      return (this.widget.series_config || []).find(
        (config) => config.series_id === series.id
      )
    },
    addSeries() {
      this.values.aggregation_series.push({
        field_id: null,
        aggregation_type: '',
      })
    },
    updateSeries(index, values) {
      Object.assign(this.values.aggregation_series[index], values)
    },
    deleteSeries(index) {
      this.values.aggregation_series.splice(index, 1)
    },
    updateGroupBy(groupBy) {
      this.values.aggregation_group_bys = groupBy ? [groupBy] : []
    },
    updateSort(sort) {
      this.values.aggregation_sorts = sort ? [sort] : []
    },
  },
}
</script>
