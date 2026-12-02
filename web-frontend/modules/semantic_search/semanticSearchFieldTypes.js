import { Registerable } from '@baserow/modules/core/registry'

/**
 * The field types whose values are text that can be searched by meaning, like
 * `text`. A type decides whether a specific field is compatible, which can depend on
 * its options. The backend has the last word: it refuses an incompatible field.
 */
export class SemanticSearchFieldType extends Registerable {
  /**
   * @param {object} field The field, or the values of the field form.
   * @returns {boolean} Whether the values of the field are text that can be indexed.
   */
  isCompatible(field) {
    return true
  }
}

const TEXT_FORMULA_TYPES = ['text', 'char', 'url']

/**
 * A formula type that isn't known yet is compatible, because the backend decides
 * once the field is saved.
 */
function isTextFormulaType(formulaType) {
  return !formulaType || TEXT_FORMULA_TYPES.includes(formulaType)
}

class FormulaLikeSemanticSearchFieldType extends SemanticSearchFieldType {
  isCompatible(field) {
    const formulaType = field.formula_type
    if (formulaType === 'array') {
      return isTextFormulaType(field.array_formula_type)
    }
    return isTextFormulaType(formulaType)
  }
}

export class TextSemanticSearchFieldType extends SemanticSearchFieldType {
  static getType() {
    return 'text'
  }
}

export class LongTextSemanticSearchFieldType extends SemanticSearchFieldType {
  static getType() {
    return 'long_text'
  }
}

export class URLSemanticSearchFieldType extends SemanticSearchFieldType {
  static getType() {
    return 'url'
  }
}

export class EmailSemanticSearchFieldType extends SemanticSearchFieldType {
  static getType() {
    return 'email'
  }
}

export class PhoneNumberSemanticSearchFieldType extends SemanticSearchFieldType {
  static getType() {
    return 'phone_number'
  }
}

export class FormulaSemanticSearchFieldType extends FormulaLikeSemanticSearchFieldType {
  static getType() {
    return 'formula'
  }
}

export class LookupSemanticSearchFieldType extends FormulaLikeSemanticSearchFieldType {
  static getType() {
    return 'lookup'
  }
}

export class RollupSemanticSearchFieldType extends FormulaLikeSemanticSearchFieldType {
  static getType() {
    return 'rollup'
  }
}

export class AISemanticSearchFieldType extends SemanticSearchFieldType {
  static getType() {
    return 'ai'
  }

  isCompatible(field) {
    return (field.ai_output_type || 'text') === 'text'
  }
}

export const semanticSearchFieldTypes = [
  TextSemanticSearchFieldType,
  LongTextSemanticSearchFieldType,
  URLSemanticSearchFieldType,
  EmailSemanticSearchFieldType,
  PhoneNumberSemanticSearchFieldType,
  FormulaSemanticSearchFieldType,
  LookupSemanticSearchFieldType,
  RollupSemanticSearchFieldType,
  AISemanticSearchFieldType,
]
