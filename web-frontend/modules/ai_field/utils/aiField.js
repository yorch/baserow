/**
 * Whether the user may generate values for the AI field. Generation overwrites the
 * cell, so it needs the right to update rows in the table (or view) and the field's
 * own write permission, just like the backend checks when starting the job.
 *
 * @param {object} app The app instance with $hasPermission and $registry.
 * @param {object} field The AI field.
 * @param {object} table The table or a minimal object with its id.
 * @param {number|null} workspaceId The workspace of the table.
 * @returns {boolean} True when the user can generate values.
 */
export function canGenerateAIFieldValues(
  { $hasPermission, $registry },
  field,
  table,
  workspaceId
) {
  return (
    $hasPermission('database.table.update_row', table, workspaceId) &&
    $registry.get('field', field.type).canWriteFieldValues(field)
  )
}
