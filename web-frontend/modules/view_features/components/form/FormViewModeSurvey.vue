<template>
  <div class="form-view-survey">
    <form
      v-if="!submitted"
      class="form-view-survey__form"
      @submit.prevent="submit()"
    >
      <div class="form-view-survey__center">
        <div class="form-view-survey__center-inner-1">
          <div class="form-view-survey__center-inner-2">
            <div
              v-for="field in visibleFields"
              :key="field.field.id"
              class="form-view-survey__question"
              :class="questionClasses(field)"
              :aria-hidden="isCurrent(field) ? null : 'true'"
              @focusin="setCurrent(field)"
            >
              <FormPageField
                :ref="'field-' + field.field.id"
                :value="values['field_' + field.field.id]"
                :slug="$route.params.slug"
                :field="field"
                :class="{ hidden: field._.hiddenViaQueryParam }"
                @input="updateValue('field_' + field.field.id, $event)"
                @focussed="setCurrent(field)"
              ></FormPageField>
              <div
                v-if="isCurrent(field)"
                class="form-view-survey__question-actions"
              >
                <Button
                  type="primary"
                  size="large"
                  :loading="isLast && loading"
                  :disabled="isLast && loading"
                >
                  {{ isLast ? submitText : $t('formViewModeSurvey.next') }}
                </Button>
              </div>
            </div>
          </div>
        </div>
      </div>
      <div class="form-view-survey__footer">
        <FormViewFooterLinks
          :show-logo="showLogo"
          show-report-abuse
          :identifier="$route.params.slug"
        ></FormViewFooterLinks>
        <div class="form-view-survey__pagination">
          <div class="form-view-survey__pagination-buttons">
            <a
              class="form-view-survey__pagination-button"
              :class="{
                'form-view-survey__pagination-button--disabled': isFirst,
              }"
              :title="$t('formViewModeSurvey.previousQuestion')"
              @click="previous()"
            >
              <i class="iconoir-nav-arrow-up"></i>
            </a>
            <a
              class="form-view-survey__pagination-button"
              :class="{
                'form-view-survey__pagination-button--disabled': isLast,
              }"
              :title="$t('formViewModeSurvey.nextQuestion')"
              @click="next()"
            >
              <i class="iconoir-nav-arrow-down"></i>
            </a>
          </div>
        </div>
      </div>
    </form>
    <FormViewSubmitted
      v-else
      :is-redirect="isRedirect"
      :submit-action-redirect-url="submitActionRedirectUrl"
      :submit-action-message="submitActionMessage"
      :show-logo="showLogo"
    ></FormViewSubmitted>
  </div>
</template>

<script>
import baseFormViewMode from '@baserow/modules/database/mixins/baseFormViewMode'
import FormPageField from '@baserow/modules/database/components/view/form/FormPageField'
import FormViewFooterLinks from '@baserow/modules/database/components/view/form/FormViewFooterLinks'
import FormViewSubmitted from '@baserow/modules/database/components/view/form/FormViewSubmitted'

/**
 * Shows one question, so one visible field, at a time. All the fields stay in the DOM
 * and are only moved out of the screen, so that the page that holds the form can
 * still validate and focus every field by the `field-<id>` reference when submitting.
 */
export default {
  name: 'FormViewModeSurvey',
  components: {
    FormPageField,
    FormViewFooterLinks,
    FormViewSubmitted,
  },
  mixins: [baseFormViewMode],
  emits: ['submit'],
  data() {
    return {
      currentIndex: 0,
    }
  },
  computed: {
    /**
     * The fields that are asked, in order. The ones that are hidden via a query
     * parameter are prefilled for the visitor and never shown as a question.
     */
    questions() {
      return this.visibleFields.filter((field) => !field._.hiddenViaQueryParam)
    },
    lastIndex() {
      return Math.max(this.questions.length - 1, 0)
    },
    // The index is kept inside of the questions because conditional fields can
    // appear and disappear while the visitor is answering.
    index() {
      return Math.min(this.currentIndex, this.lastIndex)
    },
    isFirst() {
      return this.index === 0
    },
    isLast() {
      return this.index >= this.lastIndex
    },
  },
  mounted() {
    document.addEventListener('keydown', this.onKeyDown)
  },
  beforeUnmount() {
    document.removeEventListener('keydown', this.onKeyDown)
  },
  methods: {
    questionIndex(field) {
      return this.questions.findIndex((q) => q.field.id === field.field.id)
    },
    isCurrent(field) {
      return this.questionIndex(field) === this.index
    },
    questionClasses(field) {
      const index = this.questionIndex(field)
      return {
        'form-view-survey__question--hidden': index === -1,
        'form-view-survey__question--before':
          index !== -1 && index < this.index,
        'form-view-survey__question--after': index > this.index,
      }
    },
    setCurrent(field) {
      const index = this.questionIndex(field)
      if (index !== -1) {
        this.currentIndex = index
      }
    },
    /**
     * Checks the answer of the current question the same way that the page checks all
     * of them when the form is submitted, so the visitor is stopped on the question
     * that needs attention.
     */
    isCurrentValid() {
      const field = this.questions[this.index]
      if (!field) {
        return true
      }

      // Triggers the blur of the input, so that its value is committed.
      if (document.activeElement?.blur) {
        document.activeElement.blur()
      }
      field._.touched = true

      const fieldType = this.$registry.get('field', field.field.type)
      const value = this.values['field_' + field.field.id]
      const component = this.$refs['field-' + field.field.id]?.[0]

      return !(
        (field.required && fieldType.isEmpty(field.field, value)) ||
        fieldType.getValidationError(field.field, value) !== null ||
        (component && !component.isValid())
      )
    },
    submit() {
      if (this.loading || !this.isCurrentValid()) {
        return
      }

      if (this.isLast) {
        this.$emit('submit')
      } else {
        this.go(this.index + 1)
      }
    },
    next() {
      if (this.isLast || !this.isCurrentValid()) {
        return
      }
      this.go(this.index + 1)
    },
    previous() {
      if (!this.isFirst) {
        this.go(this.index - 1)
      }
    },
    go(index) {
      this.currentIndex = index
      this.$nextTick(() => {
        const field = this.questions[index]
        const element = this.$refs['field-' + field?.field.id]?.[0]?.$el
        element
          ?.querySelector('input, textarea')
          ?.focus({ preventScroll: true })
      })
    },
    /**
     * Tab and Shift+Tab move between the questions, instead of between the inputs
     * of the page.
     */
    onKeyDown(event) {
      if (event.key !== 'Tab' || this.submitted) {
        return
      }
      event.preventDefault()
      if (event.shiftKey) {
        this.previous()
      } else {
        this.next()
      }
    },
  },
}
</script>
