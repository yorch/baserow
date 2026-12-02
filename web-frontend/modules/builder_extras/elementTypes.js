import {
  ElementType,
  FormElementType,
} from '@baserow/modules/builder/elementTypes'
import { ensureString } from '@baserow/modules/core/utils/validator'
import { uuid } from '@baserow/modules/core/utils/string'
import HTMLElement from '@baserow/modules/builder_extras/components/elements/HTMLElement'
import HTMLElementForm from '@baserow/modules/builder_extras/components/elements/HTMLElementForm'
import GraphElement from '@baserow/modules/builder_extras/components/elements/GraphElement'
import GraphElementForm from '@baserow/modules/builder_extras/components/elements/GraphElementForm'
import FileInputElement from '@baserow/modules/builder_extras/components/elements/FileInputElement'
import FileInputElementForm from '@baserow/modules/builder_extras/components/elements/FileInputElementForm'
import elementImageHTML from '@baserow/modules/builder_extras/assets/images/element-html.svg?url'
import elementImageGraph from '@baserow/modules/builder_extras/assets/images/element-graph.svg?url'
import elementImageFileInput from '@baserow/modules/builder_extras/assets/images/element-input_file.svg?url'

const MB = 1024 * 1024

export class HTMLElementType extends ElementType {
  static getType() {
    return 'html'
  }

  get name() {
    return this.app.$i18n.t('elementType.html')
  }

  get description() {
    return this.app.$i18n.t('elementType.htmlDescription')
  }

  get iconClass() {
    return 'iconoir-code'
  }

  get image() {
    return elementImageHTML
  }

  get component() {
    return HTMLElement
  }

  get generalFormComponent() {
    return HTMLElementForm
  }

  hasAuthorCode(element) {
    return true
  }

  getErrorMessage(element, applicationContext) {
    if (applicationContext?.builder?.untrusted_content) {
      return this.app.$i18n.t('builderUntrustedContent.warning')
    }
    if (!element.html?.formula) {
      return this.app.$i18n.t('elementType.errorHtmlContentMissing')
    }
    return super.getErrorMessage(element, applicationContext)
  }
}

export class GraphElementType extends ElementType {
  static getType() {
    return 'graph'
  }

  get name() {
    return this.app.$i18n.t('elementType.graph')
  }

  get description() {
    return this.app.$i18n.t('elementType.graphDescription')
  }

  get iconClass() {
    return 'iconoir-stats-up-square'
  }

  get image() {
    return elementImageGraph
  }

  get component() {
    return GraphElement
  }

  get generalFormComponent() {
    return GraphElementForm
  }

  getDefaultValues(page, values, parentElement = null) {
    return super.getDefaultValues(
      page,
      {
        labels: "'label 1,label 2,label 3'",
        series: [
          {
            uid: uuid(),
            label: "'Series 1'",
            values: "'10,20,30'",
            color: 'primary',
            chart_type: 'BAR',
          },
        ],
        ...values,
      },
      parentElement
    )
  }
}

/**
 * Whether the value of a file input element is a list, which is the case when
 * the element accepts several files.
 */
const getFiles = (element, value) => {
  if (value === null || value === undefined) {
    return []
  }
  return element.multiple ? [].concat(value) : [value]
}

export class FileInputElementType extends FormElementType {
  static getType() {
    return 'input_file'
  }

  get name() {
    return this.app.$i18n.t('elementType.fileInput')
  }

  get description() {
    return this.app.$i18n.t('elementType.fileInputDescription')
  }

  get iconClass() {
    return 'iconoir-attachment'
  }

  get image() {
    return elementImageFileInput
  }

  get component() {
    return FileInputElement
  }

  get generalFormComponent() {
    return FileInputElementForm
  }

  formDataType(element) {
    return element.multiple ? 'array' : 'file'
  }

  getDataSchema(element) {
    const file = { type: 'file' }
    return element.multiple ? { type: 'array', items: file } : file
  }

  isFileTooLarge(element, file) {
    return Boolean(file?.size) && file.size > element.max_filesize * MB
  }

  isValid(element, value) {
    const files = getFiles(element, value)
    if (files.length === 0) {
      return !element.required
    }
    return files.every((file) => !this.isFileTooLarge(element, file))
  }

  /**
   * The names and the URLs of the initial files. The two formulas are matched by
   * position, a file needs both a name and a URL to be an existing file.
   */
  getInitialFormDataValue(element, applicationContext) {
    const resolve = (formula) => {
      try {
        const resolved = this.resolveFormula(formula, {
          element,
          ...applicationContext,
        })
        return []
          .concat(resolved ?? [])
          .map((item) => ensureString(item).trim())
          .filter((item) => item !== '')
      } catch {
        return []
      }
    }

    const names = resolve(element.default_name)
    const urls = resolve(element.default_url)
    const files = urls.map((url, index) => ({
      __file__: true,
      name: names[index] || url.split('?')[0].split('/').filter(Boolean).pop(),
      url,
    }))

    if (files.length === 0) {
      return element.multiple ? [] : null
    }
    return element.multiple ? files : files[0]
  }

  /**
   * The new files are sent as multipart files next to the JSON of the action. The
   * file moves from the value to the `files` map, and the value only keeps the
   * key it can be found with. Existing files are only referenced by their URL.
   */
  beforeActionDispatchContext(element, value, files) {
    const prepare = (file) => {
      if (!file || typeof file !== 'object') {
        return file
      }
      const { data, ...rest } = file
      if (!data) {
        return rest
      }
      const key = uuid()
      files[key] = data
      return { ...rest, file: key }
    }

    if (Array.isArray(value)) {
      return value.map(prepare)
    }
    return prepare(value)
  }

  getDisplayName(element, applicationContext) {
    const resolvedName = ensureString(
      this.resolveFormula(element.label, applicationContext)
    ).trim()
    return resolvedName || this.name
  }
}
