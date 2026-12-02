<template>
  <ABFormGroup
    :label="resolvedLabel"
    :label-format="element.label?.format"
    :error-message="errorMessage"
    :required="element.required"
    :style="getStyleOverride('input')"
  >
    <div
      class="file-input-element"
      :class="{ 'file-input-element--dragging': dragging }"
      role="button"
      tabindex="0"
      @click="openFileSelector"
      @keydown.enter.prevent="openFileSelector"
      @keydown.space.prevent="openFileSelector"
      @dragover.prevent="dragging = true"
      @dragleave.prevent="dragging = false"
      @drop.prevent="onDrop"
    >
      <input
        ref="input"
        class="file-input-element__input"
        type="file"
        tabindex="-1"
        :multiple="element.multiple"
        :accept="accept"
        @click.stop
        @change="onChange"
      />
      <i class="file-input-element__icon iconoir-upload" aria-hidden="true" />
      <span class="file-input-element__help">{{ resolvedHelpText }}</span>
    </div>
    <ul v-if="files.length > 0" class="file-input-element__files">
      <li
        v-for="(file, index) in files"
        :key="`${index}-${file.name}`"
        class="file-input-element__file"
      >
        <img
          v-if="element.preview && previewUrl(file)"
          class="file-input-element__preview"
          :src="previewUrl(file)"
          :alt="file.name"
        />
        <span class="file-input-element__name">{{ file.name }}</span>
        <button
          type="button"
          class="file-input-element__remove"
          :aria-label="$t('fileInputElement.remove')"
          @click.stop="removeFile(index)"
        >
          <i class="iconoir-cancel" aria-hidden="true" />
        </button>
      </li>
    </ul>
  </ABFormGroup>
</template>

<script>
import formElement from '@baserow/modules/builder/mixins/formElement'
import { ensureString } from '@baserow/modules/core/utils/validator'

export default {
  name: 'FileInputElement',
  mixins: [formElement],
  props: {
    /**
     * @type {Object}
     * @property {boolean} multiple - Whether several files can be selected.
     * @property {number} max_filesize - The maximum size of a file in MB.
     * @property {Array} allowed_filetypes - The accepted extensions or types.
     * @property {boolean} preview - Whether to show a preview of the images.
     */
    element: {
      type: Object,
      required: true,
    },
  },
  data() {
    return {
      dragging: false,
      objectUrls: new Map(),
    }
  },
  computed: {
    resolvedLabel() {
      return ensureString(this.resolveFormula(this.element.label))
    },
    resolvedHelpText() {
      return (
        ensureString(this.resolveFormula(this.element.help_text)).trim() ||
        this.$t('fileInputElement.defaultHelpText')
      )
    },
    accept() {
      return (this.element.allowed_filetypes || [])
        .map((type) => type.trim())
        .filter(Boolean)
        .map((type) =>
          type.includes('/') || type.startsWith('.') ? type : `.${type}`
        )
        .join(',')
    },
    files() {
      const value = this.inputValue
      if (value === null || value === undefined) {
        return []
      }
      return Array.isArray(value) ? value : [value]
    },
  },
  beforeUnmount() {
    for (const url of this.objectUrls.values()) {
      URL.revokeObjectURL(url)
    }
  },
  methods: {
    openFileSelector() {
      if (!this.isEditMode) {
        this.$refs.input.click()
      }
    },
    onChange(event) {
      this.addFiles(Array.from(event.target.files || []))
      // The same file can be selected again after it's been removed.
      event.target.value = ''
    },
    onDrop(event) {
      this.dragging = false
      if (!this.isEditMode) {
        this.addFiles(Array.from(event.dataTransfer?.files || []))
      }
    },
    addFiles(newFiles) {
      if (newFiles.length === 0) {
        return
      }
      const added = newFiles.map((file) => ({
        __file__: true,
        name: file.name,
        size: file.size,
        data: file,
      }))
      this.inputValue = this.element.multiple
        ? [...this.files, ...added]
        : added[0]
      this.handleFormElementChange()
    },
    removeFile(index) {
      const remaining = this.files.filter((_, i) => i !== index)
      this.inputValue = this.element.multiple ? remaining : null
      this.handleFormElementChange()
    },
    previewUrl(file) {
      if (file.url) {
        return file.url
      }
      if (file.data && file.data.type?.startsWith('image/')) {
        if (!this.objectUrls.has(file.data)) {
          this.objectUrls.set(file.data, URL.createObjectURL(file.data))
        }
        return this.objectUrls.get(file.data)
      }
      return null
    },
    getErrorMessage() {
      const tooLarge = this.files.some((file) =>
        this.elementType.isFileTooLarge(this.element, file)
      )
      return tooLarge
        ? this.$t('fileInputElement.fileSizeExceeded', {
            max: this.element.max_filesize,
          })
        : this.$t('error.requiredField')
    },
  },
}
</script>
