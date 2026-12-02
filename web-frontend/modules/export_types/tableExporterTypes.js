import { TableExporterType } from '@baserow/modules/database/exporterTypes'
import { GridViewType } from '@baserow/modules/database/viewTypes'
import TableJSONExporter from '@baserow/modules/export_types/components/TableJSONExporter'
import TableXMLExporter from '@baserow/modules/export_types/components/TableXMLExporter'
import TableExcelExporter from '@baserow/modules/export_types/components/TableExcelExporter'
import TableFileExporter from '@baserow/modules/export_types/components/TableFileExporter'

class GridTableExporterType extends TableExporterType {
  getCanExportTable() {
    return true
  }

  getSupportedViews() {
    return [GridViewType.getType()]
  }
}

export class JSONTableExporterType extends GridTableExporterType {
  static getType() {
    return 'json'
  }

  getIconClass() {
    return 'baserow-icon-file-code'
  }

  getName() {
    return this.app.$i18n.t('exporterType.json')
  }

  getFormComponent() {
    return TableJSONExporter
  }
}

export class XMLTableExporterType extends GridTableExporterType {
  static getType() {
    return 'xml'
  }

  getIconClass() {
    return 'baserow-icon-file-code'
  }

  getName() {
    return this.app.$i18n.t('exporterType.xml')
  }

  getFormComponent() {
    return TableXMLExporter
  }
}

export class ExcelTableExporterType extends GridTableExporterType {
  static getType() {
    return 'excel'
  }

  getIconClass() {
    return 'baserow-icon-file-excel'
  }

  getName() {
    return this.app.$i18n.t('exporterType.excel')
  }

  getFileExtension() {
    return 'xlsx'
  }

  getFormComponent() {
    return TableExcelExporter
  }
}

export class FileTableExporterType extends GridTableExporterType {
  static getType() {
    return 'file'
  }

  getIconClass() {
    return 'baserow-icon-file-code'
  }

  getName() {
    return this.app.$i18n.t('exporterType.file')
  }

  getFileExtension() {
    return 'zip'
  }

  getFormComponent() {
    return TableFileExporter
  }
}

export const tableExporterTypes = [
  JSONTableExporterType,
  XMLTableExporterType,
  ExcelTableExporterType,
  FileTableExporterType,
]
