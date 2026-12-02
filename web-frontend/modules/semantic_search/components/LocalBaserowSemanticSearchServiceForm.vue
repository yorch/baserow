<template>
  <form :class="{ 'service-form--small': small }" @submit.prevent>
    <div class="row">
      <div class="col col-12">
        <LocalBaserowServiceForm
          :application="application"
          :service-type="serviceType"
          :default-values="defaultValues"
          :databases="databases"
          @values-changed="values = { ...values, ...$event }"
        ></LocalBaserowServiceForm>
      </div>
    </div>

    <template v-if="!fieldsLoading && values.table_id">
      <LocalBaserowSemanticSearchSettings
        v-if="small"
        :values="values"
        :table-fields="tableFields"
        :validation="v$"
        :max-result-limit="maxResultLimit"
      />
      <ServiceRefinementForms
        :small="small"
        :values="values"
        :table-fields="tableFields"
        show-filter
      >
        <template #leading-tabs>
          <Tab
            v-if="!small"
            :title="$t('localBaserowSemanticSearchForm.searchTab')"
            class="service-form__search-form-tab"
          >
            <LocalBaserowSemanticSearchSettings
              :values="values"
              :table-fields="tableFields"
              :validation="v$"
              :max-result-limit="maxResultLimit"
            />
          </Tab>
        </template>
      </ServiceRefinementForms>
    </template>
    <div v-if="fieldsLoading" class="loading-spinner"></div>
  </form>
</template>

<script>
import { useVuelidate } from '@vuelidate/core'
import {
  required,
  minValue,
  maxValue,
  between,
  helpers,
  integer,
} from '@vuelidate/validators'
import form from '@baserow/modules/core/mixins/form'
import Tab from '@baserow/modules/core/components/Tab'
import localBaserowService from '@baserow/modules/integrations/localBaserow/mixins/localBaserowService'
import ServiceRefinementForms from '@baserow/modules/integrations/localBaserow/components/services/ServiceRefinementForms'
import LocalBaserowServiceForm from '@baserow/modules/integrations/localBaserow/components/services/LocalBaserowServiceForm'
import LocalBaserowSemanticSearchSettings from '@baserow/modules/semantic_search/components/LocalBaserowSemanticSearchSettings'

export default {
  name: 'LocalBaserowSemanticSearchServiceForm',
  components: {
    LocalBaserowServiceForm,
    LocalBaserowSemanticSearchSettings,
    ServiceRefinementForms,
    Tab,
  },
  mixins: [form, localBaserowService],
  setup() {
    return { v$: useVuelidate({ $lazy: true }) }
  },
  data() {
    return {
      allowedValues: [
        'table_id',
        'view_id',
        'search_all_fields',
        'search_field_ids',
        'search_query',
        'include_all_fields',
        'included_field_ids',
        'max_results',
        'min_similarity',
        'filters',
        'filter_groups',
        'filter_type',
      ],
      values: {
        table_id: null,
        view_id: null,
        search_all_fields: true,
        search_field_ids: [],
        search_query: {},
        include_all_fields: true,
        included_field_ids: [],
        max_results: 10,
        min_similarity: null,
        filters: [],
        filter_groups: [],
        filter_type: 'AND',
      },
    }
  },
  computed: {
    // The most results the instance allows.
    maxResultLimit() {
      return (
        this.$store.getters['settings/get'].semantic_search?.max_results ?? null
      )
    },
  },
  watch: {
    // The chosen fields belong to the table they were chosen in. The backend does
    // the same, this makes the form show it. The first table is no change.
    'values.table_id'(newTableId, oldTableId) {
      if (
        oldTableId !== null &&
        oldTableId !== undefined &&
        newTableId !== oldTableId
      ) {
        this.values.search_field_ids = []
        this.values.search_all_fields = true
        this.values.included_field_ids = []
        this.values.include_all_fields = true
      }
    },
  },
  validations() {
    const maxResults = {
      required: helpers.withMessage(this.$t('error.requiredField'), required),
      integer: helpers.withMessage(this.$t('error.integerField'), integer),
      minValue: helpers.withMessage(
        this.$t('error.minValueField', { min: 1 }),
        minValue(1)
      ),
    }
    if (this.maxResultLimit) {
      maxResults.maxValue = helpers.withMessage(
        this.$t('error.maxValueField', { max: this.maxResultLimit }),
        maxValue(this.maxResultLimit)
      )
    }
    return {
      values: {
        max_results: maxResults,
        min_similarity: {
          between: helpers.withMessage(
            this.$t('localBaserowSemanticSearchForm.minSimilarityHelper'),
            between(0, 1)
          ),
        },
      },
    }
  },
}
</script>
