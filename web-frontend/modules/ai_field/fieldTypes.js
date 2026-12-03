import { FieldType } from '@baserow/modules/database/fieldTypes'
import FieldAISubForm from '@baserow/modules/ai_field/components/FieldAISubForm'
import FunctionalGridViewFieldAI from '@baserow/modules/ai_field/components/FunctionalGridViewFieldAI'
import GridViewFieldAI from '@baserow/modules/ai_field/components/GridViewFieldAI'
import RowEditFieldAI from '@baserow/modules/ai_field/components/RowEditFieldAI'
import GenerateAIValuesSelectionItem from '@baserow/modules/ai_field/components/GenerateAIValuesSelectionItem'

const DEFAULT_OUTPUT_TYPE = 'text'

/**
 * The methods that depend on how the values of the field look like. The AI field
 * stores its values like a regular field, so they are answered by the field type
 * of the output (a long text field for the text output, a single select field
 * for the choice output).
 */
const DELEGATED_METHODS = [
  'getCardComponent',
  'getRowHistoryEntryComponent',
  'getFormViewFieldComponents',
  'prepareFormViewFieldForFormEditInput',
  'getGroupByComponent',
  'getCompatibleFilterFieldType',
  'getCardValueHeight',
  'parseDefaultRowValue',
  'getEmptyValue',
  'getDefaultValue',
  'isEmptyForGrouping',
  'isEmpty',
  'isEqual',
  'getValidationError',
  'getCanSortInView',
  'isSearchable',
  'getCanGroupByInView',
  'getRowValueFromGroupValue',
  'getGroupValueFromRowValue',
  'toHumanReadableString',
  'toAggregationString',
  'toSearchableString',
  'getSort',
  'getGroupBySort',
  'getSortIndicator',
  'getSortTypes',
  'prepareValueForCopy',
  'prepareRichValueForCopy',
  'prepareValueForPaste',
  'prepareValueForDuplicate',
  'prepareValueForUpdate',
  'getDocsDataType',
  'getDocsDescription',
  'getDocsRequestExample',
  'getDocsResponseExample',
  'getContainsFilterFunction',
  'getContainsWordFilterFunction',
  'getStartsWithFilterFunction',
  'containsFilter',
  'notContainsFilter',
  'containsWordFilter',
  'startsWithFilter',
  'doesntContainWordFilter',
  'getFilterInputComponent',
  'parseFilterValue',
  'formatFilterValue',
  'canBeReferencedByFormulaField',
  'canRepresentFiles',
  'toBaserowFormulaType',
  'parseInputValue',
  'parseFromLinkedRowItemValue',
  'parseQueryParameter',
  'canParseQueryParameter',
  'canUpsert',
  'shouldFetchFieldSelectOptions',
  'acceptSplitCommaSeparatedSelectOptions',
  'getCanImport',
]

export class AIFieldType extends FieldType {
  static getType() {
    return 'ai'
  }

  static getIconClass() {
    return 'iconoir-sparks'
  }

  getName() {
    return this.app.$i18n.t('aiFieldType.name')
  }

  getAlias() {
    return 'artificial intelligence generate gpt llm prompt'
  }

  getFormComponent() {
    return FieldAISubForm
  }

  getRowEditFieldComponent(field) {
    return RowEditFieldAI
  }

  /**
   * The cell renders the generated value through the component of the output field
   * type, but it adds the action that generates it.
   */
  getGridViewFieldComponent(field) {
    return GridViewFieldAI
  }

  getFunctionalGridViewFieldComponent(field) {
    return FunctionalGridViewFieldAI
  }

  getGridViewContextItemsOnCellsSelection(field) {
    return [GenerateAIValuesSelectionItem]
  }

  getCanBePrimaryField() {
    return false
  }

  canBeDefaultValue() {
    return false
  }

  canHaveDbIndex() {
    return false
  }

  /**
   * @returns {string} The type of the output of the field, text when the field
   *   doesn't tell.
   */
  getOutputTypeName(field) {
    return field?.ai_output_type || DEFAULT_OUTPUT_TYPE
  }

  /**
   * @returns {FieldType} The field type that answers for the values of the field.
   */
  getOutputFieldType(field) {
    const outputTypeName = this.getOutputTypeName(field)
    const { $registry } = this.app
    const outputType = $registry.exists('aiFieldOutputType', outputTypeName)
      ? $registry.get('aiFieldOutputType', outputTypeName)
      : $registry.get('aiFieldOutputType', DEFAULT_OUTPUT_TYPE)
    return $registry.get('field', outputType.getBaserowFieldType())
  }

  /**
   * @returns {string|null} The first problem the backend found that prevents the
   *   values of the field from being generated.
   */
  getError(field) {
    return field?.error || null
  }
}

for (const name of DELEGATED_METHODS) {
  AIFieldType.prototype[name] = function (...args) {
    // The field is not always the first argument, but is recognizable.
    const field = args.find(
      (arg) =>
        arg !== null && typeof arg === 'object' && 'ai_output_type' in arg
    )
    const target = this.getOutputFieldType(field)
    return target[name](...args)
  }
}
