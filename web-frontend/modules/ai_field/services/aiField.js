export default (client) => {
  return {
    /**
     * Starts a job that generates the values of the given rows.
     */
    generateValues(fieldId, rowIds) {
      return client.post(
        `/database/fields/${fieldId}/generate-ai-field-values/`,
        { row_ids: rowIds }
      )
    },
    /**
     * Starts a job that generates the values of the rows of a view, or of the
     * whole table when no view is given.
     */
    generateValuesForView(fieldId, { viewId = null, onlyEmpty = false } = {}) {
      const body = { type: 'generate_ai_values', field_id: fieldId }
      if (viewId !== null) {
        body.view_id = viewId
      }
      if (onlyEmpty) {
        body.only_empty = true
      }
      return client.post(`/jobs/`, body)
    },
    /**
     * Asks the model for a formula that does what the prompt describes.
     */
    generateFormula(tableId, { aiType, aiModel, aiTemperature, aiPrompt }) {
      const body = { ai_type: aiType, ai_model: aiModel, ai_prompt: aiPrompt }
      if (aiTemperature !== null && aiTemperature !== undefined) {
        body.ai_temperature = aiTemperature
      }
      return client.post(
        `/database/fields/table/${tableId}/generate-ai-formula/`,
        body
      )
    },
  }
}
