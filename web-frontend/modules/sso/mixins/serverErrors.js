/**
 * Shows the field errors the backend answered with next to the form fields. The
 * form must have the `serverErrors` data of the `authProviderForm` mixin, an
 * object that maps field names to the list of `{ code, detail }` errors, and
 * implement `serverErrorMessage(name, code)`.
 */
export default {
  methods: {
    serverFieldError(name) {
      const errors = this.serverErrors?.[name]
      if (!errors || errors.length === 0) {
        return ''
      }
      return this.serverErrorMessage(name, errors[0].code)
    },
    clearServerError(name) {
      if (this.serverErrors?.[name]) {
        const { [name]: _removed, ...rest } = this.serverErrors
        this.serverErrors = rest
      }
    },
  },
}
