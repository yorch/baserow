import {
  DataSourceServiceTypeMixin,
  getFilesGroup,
  getWorkflowGroup,
  ServiceType,
  WorkflowActionServiceTypeMixin,
} from '@baserow/modules/core/serviceTypes'
import CoreCodeServiceForm from '@baserow/modules/builder_extras/components/services/CoreCodeServiceForm'
import CoreXLSFileReaderServiceForm from '@baserow/modules/builder_extras/components/services/CoreXLSFileReaderServiceForm'

/**
 * Runs the JavaScript code of the user in a sandbox, with the formulas of the
 * injections as the context. The returned object is the result of the service.
 */
export class CoreCodeServiceType extends WorkflowActionServiceTypeMixin(
  ServiceType
) {
  static getType() {
    return 'code'
  }

  get name() {
    return this.app.$i18n.t('serviceType.coreCode')
  }

  get description() {
    return this.app.$i18n.t('serviceType.coreCodeDescription')
  }

  get icon() {
    return 'iconoir-code'
  }

  get group() {
    return getWorkflowGroup(this.app)
  }

  get formComponent() {
    return CoreCodeServiceForm
  }

  getErrorMessage({ service, ...rest }) {
    // The code is undefined when the service is not loaded, or in preview and
    // published mode.
    if (service?.code !== undefined && !service.code.trim()) {
      return this.app.$i18n.t('serviceType.errorCodeMissing')
    }
    return super.getErrorMessage({ service, ...rest })
  }

  getDataSchema(service) {
    return service.schema
  }

  getOrder() {
    return 4
  }
}

/**
 * Reads the rows of an XLS or XLSX file. It is only used by the workflow actions
 * and the automation nodes, so it's never offered in the data source picker.
 */
export class CoreXLSFileReaderServiceType extends DataSourceServiceTypeMixin(
  WorkflowActionServiceTypeMixin(ServiceType)
) {
  static getType() {
    return 'xls_file_reader'
  }

  get name() {
    return this.app.$i18n.t('serviceType.coreXLSFileReader')
  }

  get description() {
    return this.app.$i18n.t('serviceType.coreXLSFileReaderDescription')
  }

  get icon() {
    return 'iconoir-page'
  }

  get group() {
    return getFilesGroup(this.app)
  }

  returnsList(service) {
    return true
  }

  get hiddenInDataSourcePicker() {
    return true
  }

  getRecordName(service, record) {
    return record?.name || record?.id || ''
  }

  getIdProperty(service, record) {
    return record?.id != null ? 'id' : '_id'
  }

  getResult(service, data) {
    return data.results
  }

  getErrorMessage({ service, ...rest }) {
    if (service?.file !== undefined && !service.file?.formula) {
      return this.app.$i18n.t('serviceType.errorXLSFileMissing')
    }
    return super.getErrorMessage({ service, ...rest })
  }

  getDataSchema(service) {
    return service.schema
  }

  get formComponent() {
    return CoreXLSFileReaderServiceForm
  }

  getOrder() {
    return 7
  }
}
