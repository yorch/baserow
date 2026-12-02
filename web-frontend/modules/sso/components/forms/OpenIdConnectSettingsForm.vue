<script>
import { useVuelidate } from '@vuelidate/core'
import OAuth2SettingsForm from '@baserow/modules/sso/components/forms/OAuth2SettingsForm'

/**
 * OpenID Connect needs the URL of the provider, which is used to discover its
 * configuration, and the settings of how the user is read from the response.
 */
export default {
  name: 'OpenIdConnectSettingsForm',
  extends: OAuth2SettingsForm,
  // The setup of the extended component is not inherited.
  setup() {
    return { v$: useVuelidate({ $lazy: true }) }
  },
  computed: {
    showBaseUrl() {
      return true
    },
    showResponseSettings() {
      return true
    },
  },
}
</script>
