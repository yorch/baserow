<script>
import { useVuelidate } from '@vuelidate/core'
import OAuth2SettingsForm from '@baserow/modules/sso/components/forms/OAuth2SettingsForm'

/**
 * GitLab can be self hosted, so the URL of the instance is asked too.
 */
export default {
  name: 'GitLabSettingsForm',
  extends: OAuth2SettingsForm,
  // The setup of the extended component is not inherited.
  setup() {
    return { v$: useVuelidate({ $lazy: true }) }
  },
  computed: {
    showBaseUrl() {
      return true
    },
  },
}
</script>
