<template>
  <div class="form-view-survey form-view-survey--preview">
    <div class="form-view-survey__center">
      <div class="form-view-survey__center-inner-1">
        <div class="form-view-survey__center-inner-2">
          <div
            v-for="(field, index) in fields"
            :key="field.id"
            class="form-view-survey__question"
            :class="questionClasses(index)"
            @focusin="currentIndex = index"
            @click="currentIndex = index"
          >
            <FormViewField
              :database="database"
              :table="table"
              :view="view"
              :field="field"
              :field-options="fieldOptions[field.id]"
              :fields="fields"
              :read-only="readOnly"
              :add-handle="false"
              :get-scroll-area-element="getScrollAreaElement"
              @hide="hideField(field, index)"
              @updated-field-options="
                updateFieldOptionsOfField(view, field, $event)
              "
            ></FormViewField>
            <div
              v-if="index === currentIndex"
              class="form-view-survey__question-actions"
            >
              <template v-if="index === fields.length - 1">
                <Editable
                  ref="submit_text"
                  class="button button--primary button--large"
                  :class="{
                    'form-view__submit-button-editing': editingSubmitText,
                  }"
                  :value="view.submit_text"
                  @change="updateForm({ submit_text: $event.value })"
                  @editing="editingSubmitText = $event"
                ></Editable>
                <a
                  v-if="!readOnly"
                  class="form-view__edit"
                  :class="{ 'form-view__edit--hidden': editingSubmitText }"
                  @click="$refs.submit_text[0].edit()"
                >
                  <i class="form-view__edit-icon iconoir-edit-pencil"></i>
                </a>
              </template>
              <Button v-else type="primary" size="large" @click="next()">
                {{ $t('formViewModeSurvey.next') }}
              </Button>
            </div>
          </div>
          <div
            class="form-view-survey__question"
            :class="questionClasses(fields.length)"
            @focusin="currentIndex = fields.length"
            @click="currentIndex = fields.length"
          >
            <div v-if="fields.length === 0" class="form-view__no-fields">
              <div class="form-view__no-fields-title">
                {{ $t('formViewModePreviewForm.noFieldsTitle') }}
              </div>
              <div class="form-view__no-fields-content">
                {{ $t('formViewModePreviewForm.noFieldsContent') }}
              </div>
            </div>
            <FormViewMetaControls
              v-else
              :view="view"
              :database="database"
              :read-only="readOnly"
              @updated-form="updateForm($event)"
            ></FormViewMetaControls>
          </div>
        </div>
      </div>
    </div>
    <div class="form-view-survey__footer">
      <div class="form-view-survey__footer-links">
        <FormViewFooterLinks :show-logo="view.show_logo"></FormViewFooterLinks>
        <a
          v-if="!readOnly && fields.length > 1"
          ref="orderFieldsLink"
          class="form-view-survey__order-fields"
          @click="$refs.orderFieldsContext.toggle($refs.orderFieldsLink)"
        >
          <i class="iconoir-sort"></i>
          {{ $t('formViewModePreviewSurvey.orderFields') }}
        </a>
      </div>
      <div class="form-view-survey__pagination">
        <div class="form-view-survey__pagination-buttons">
          <a
            class="form-view-survey__pagination-button"
            :class="{
              'form-view-survey__pagination-button--disabled':
                currentIndex === 0,
            }"
            :title="$t('formViewModePreviewSurvey.previousQuestion')"
            @click="previous()"
          >
            <i class="iconoir-nav-arrow-up"></i>
          </a>
          <a
            class="form-view-survey__pagination-button"
            :class="{
              'form-view-survey__pagination-button--disabled':
                currentIndex === fields.length,
            }"
            :title="$t('formViewModePreviewSurvey.nextQuestion')"
            @click="next()"
          >
            <i class="iconoir-nav-arrow-down"></i>
          </a>
        </div>
      </div>
    </div>
    <ViewFieldsContext
      ref="orderFieldsContext"
      :database="database"
      :fields="fields"
      :view="view"
      :field-options="fieldOptions"
      :allow-hiding-fields="false"
      @update-order="orderFields($event.order)"
    ></ViewFieldsContext>
  </div>
</template>

<script>
import FormViewField from '@baserow/modules/database/components/view/form/FormViewField'
import FormViewFooterLinks from '@baserow/modules/database/components/view/form/FormViewFooterLinks'
import FormViewMetaControls from '@baserow/modules/database/components/view/form/FormViewMetaControls'
import ViewFieldsContext from '@baserow/modules/database/components/view/ViewFieldsContext'
import formViewHelpers from '@baserow/modules/database/mixins/formViewHelpers'

/**
 * The editor of a survey: it shows the same one question at a time layout as the
 * public survey, but every question can be edited. The last "question" is where the
 * message that is shown after submitting can be configured.
 */
export default {
  name: 'FormViewModePreviewSurvey',
  components: {
    FormViewField,
    FormViewFooterLinks,
    FormViewMetaControls,
    ViewFieldsContext,
  },
  mixins: [formViewHelpers],
  props: {
    database: {
      type: Object,
      required: true,
    },
    table: {
      type: Object,
      required: true,
    },
    view: {
      type: Object,
      required: true,
    },
    fields: {
      type: Array,
      required: true,
    },
    readOnly: {
      type: Boolean,
      required: true,
    },
    // Resolves the scrollable preview container owned by FormViewPreview.
    getScrollAreaElement: {
      type: Function,
      required: false,
      default: null,
    },
  },
  emits: ['ordered-fields'],
  data() {
    return {
      currentIndex: 0,
      editingSubmitText: false,
    }
  },
  watch: {
    // Fields can be removed or hidden, so the current question must still exist.
    'fields.length'(length) {
      if (this.currentIndex > length) {
        this.currentIndex = length
      }
    },
  },
  methods: {
    questionClasses(index) {
      return {
        'form-view-survey__question--before': index < this.currentIndex,
        'form-view-survey__question--after': index > this.currentIndex,
      }
    },
    next() {
      this.currentIndex = Math.min(this.currentIndex + 1, this.fields.length)
    },
    previous() {
      this.currentIndex = Math.max(this.currentIndex - 1, 0)
    },
    hideField(field, index) {
      this.currentIndex = Math.max(index - 1, 0)
      this.updateFieldOptionsOfField(this.view, field, { enabled: false })
    },
    orderFields(order) {
      // The context also lists the primary field, which isn't always in the form.
      const ids = this.fields.map(({ id }) => id)
      this.$emit(
        'ordered-fields',
        order.filter((id) => ids.includes(id))
      )
    },
  },
}
</script>
