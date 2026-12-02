/**
 * The code a new code service starts with.
 */
export const DEFAULT_CODE = `function main(context) {
  return { message: 'Hello from Baserow' }
}
`

const IDENTIFIER_REGEX = /^[A-Za-z_$][A-Za-z0-9_$]*$/

/**
 * Validates the name of an injection, which becomes a property of the context
 * the code receives.
 *
 * @param {string} name The name to validate.
 * @returns {string|null} The key of the error message, `null` when it's valid.
 */
export const getInjectionNameError = (name) => {
  if (!name || !String(name).trim()) {
    return 'coreCodeServiceForm.injectionNameRequired'
  }
  if (!IDENTIFIER_REGEX.test(name)) {
    return 'coreCodeServiceForm.injectionNameInvalid'
  }
  return null
}
