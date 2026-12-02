// The types of fields that can be used for the properties of a user. They are
// the same as the ones the backend accepts.
export const EMAIL_FIELD_TYPES = ['email', 'text', 'long_text']
export const NAME_FIELD_TYPES = ['email', 'text', 'long_text', 'number', 'uuid']
export const ROLE_FIELD_TYPES = ['text', 'single_select', 'formula']
export const PASSWORD_FIELD_TYPES = ['password']

/**
 * The tables of which the rows can be the users: the tables that are synced from
 * another source can't be changed by the application.
 */
export const supportedTables = (tables) =>
  (tables || []).filter(
    (table) => !table.is_data_sync && !table.is_two_way_data_sync
  )

/**
 * The password field must be one of the fields of the user table, so the
 * fields are the ones of the table of the user source.
 */
export const filterFieldsByTypes = (fields, types) =>
  (fields || []).filter((field) => types.includes(field.type))
