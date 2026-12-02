import FormulaFieldAI from '@baserow/modules/ai_field/components/FormulaFieldAI'

/**
 * Makes the formula field form render the "generate with AI" helper below its
 * formula input, by extending the hook the formula field type offers for that.
 */
export function extendFormulaFieldType(registry) {
  const formulaFieldType = registry.get('field', 'formula')
  const original =
    formulaFieldType.getAdditionalFormInputComponents.bind(formulaFieldType)
  formulaFieldType.getAdditionalFormInputComponents = () => [
    ...original(),
    FormulaFieldAI,
  ]
}
