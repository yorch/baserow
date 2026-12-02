<template>
  <div class="custom-code-setting">
    <h2 class="box__title">{{ $t('customCodeSetting.title') }}</h2>
    <Error :error="error" />
    <Alert v-if="builder.untrusted_content" type="warning">
      <template #title>{{ $t('customCodeSetting.untrustedTitle') }}</template>
      <p>{{ $t('builderUntrustedContent.warning') }}</p>
    </Alert>
    <Alert v-if="success" type="success">
      <template #title>{{ $t('customCodeSetting.updatedTitle') }}</template>
      <p>{{ $t('customCodeSetting.updatedDescription') }}</p>
    </Alert>

    <FormGroup
      class="margin-bottom-2"
      :label="$t('customCodeSetting.css')"
      small-label
    >
      <FormTextarea
        v-model="css"
        :rows="6"
        spellcheck="false"
        :placeholder="$t('customCodeSetting.cssPlaceholder')"
      />
    </FormGroup>
    <FormGroup
      class="margin-bottom-2"
      :label="$t('customCodeSetting.js')"
      small-label
    >
      <FormTextarea
        v-model="js"
        :rows="6"
        spellcheck="false"
        :placeholder="$t('customCodeSetting.jsPlaceholder')"
      />
    </FormGroup>
    <FormGroup
      class="margin-bottom-2"
      :label="$t('customCodeSetting.headHtml')"
      small-label
    >
      <FormTextarea
        v-model="headHtml"
        :rows="6"
        spellcheck="false"
        :placeholder="$t('customCodeSetting.headHtmlPlaceholder')"
      />
      <template #helper>{{ $t('customCodeSetting.headHtmlHelp') }}</template>
    </FormGroup>

    <div class="custom-code-setting__scripts-title">
      {{ $t('customCodeSetting.scripts') }}
    </div>
    <div
      v-for="(script, index) in scripts"
      :key="index"
      class="custom-code-setting__script"
    >
      <FormGroup
        class="margin-bottom-2"
        :label="$t('customCodeSetting.scriptType')"
        small-label
      >
        <Dropdown
          :model-value="script.type"
          @update:model-value="updateScript(index, { type: $event })"
        >
          <DropdownItem
            v-for="option in typeOptions"
            :key="option.value"
            :name="option.name"
            :value="option.value"
          />
        </Dropdown>
      </FormGroup>
      <FormGroup
        class="margin-bottom-2"
        :label="$t('customCodeSetting.scriptUrl')"
        small-label
        required
        :error-message="getUrlError(script.url)"
      >
        <FormInput
          :model-value="script.url"
          placeholder="https://"
          @update:model-value="updateScript(index, { url: $event })"
        />
      </FormGroup>
      <FormGroup
        v-if="script.type === 'javascript'"
        class="margin-bottom-2"
        :label="$t('customCodeSetting.loadType')"
        small-label
      >
        <Dropdown
          :model-value="script.load_type"
          @update:model-value="updateScript(index, { load_type: $event })"
        >
          <DropdownItem
            v-for="option in loadTypeOptions"
            :key="option.value"
            :name="option.name"
            :value="option.value"
          />
        </Dropdown>
      </FormGroup>
      <FormGroup
        class="margin-bottom-2"
        :label="$t('customCodeSetting.crossorigin')"
        small-label
      >
        <Dropdown
          :model-value="script.crossorigin"
          @update:model-value="updateScript(index, { crossorigin: $event })"
        >
          <DropdownItem
            v-for="option in crossoriginOptions"
            :key="option.value"
            :name="option.name"
            :value="option.value"
          />
        </Dropdown>
      </FormGroup>
      <ButtonText
        icon="iconoir-bin"
        size="small"
        type="secondary"
        @click="removeScript(index)"
      >
        {{ $t('customCodeSetting.removeScript') }}
      </ButtonText>
    </div>
    <ButtonText icon="iconoir-plus" type="secondary" @click="addScript">
      {{ $t('customCodeSetting.addScript') }}
    </ButtonText>

    <div class="actions actions--right">
      <Button
        :loading="actionInProgress"
        :disabled="actionInProgress || invalid"
        size="large"
        @click="save"
      >
        {{ $t('action.save') }}
      </Button>
    </div>
  </div>
</template>

<script>
import error from '@baserow/modules/core/mixins/error'
import {
  getScriptUrlError,
  getScriptsPayload,
} from '@baserow/modules/builder_extras/utils/customCodeSetting'

export default {
  name: 'CustomCodeSetting',
  mixins: [error],
  props: {
    builder: {
      type: Object,
      required: true,
    },
  },
  data() {
    return {
      css: this.builder.custom_code?.css || '',
      js: this.builder.custom_code?.js || '',
      headHtml: this.builder.head_html || '',
      scripts: (this.builder.scripts || []).map((script) => ({ ...script })),
      actionInProgress: false,
      success: false,
    }
  },
  computed: {
    typeOptions() {
      return [
        {
          name: this.$t('customCodeSetting.typeJavascript'),
          value: 'javascript',
        },
        {
          name: this.$t('customCodeSetting.typeStylesheet'),
          value: 'stylesheet',
        },
      ]
    },
    loadTypeOptions() {
      return [
        { name: this.$t('customCodeSetting.loadNone'), value: '' },
        { name: 'defer', value: 'defer' },
        { name: 'async', value: 'async' },
      ]
    },
    crossoriginOptions() {
      return [
        { name: this.$t('customCodeSetting.crossoriginNone'), value: '' },
        { name: 'anonymous', value: 'anonymous' },
        { name: 'credentials', value: 'credentials' },
      ]
    },
    invalid() {
      return this.scripts.some((script) => getScriptUrlError(script.url))
    },
  },
  methods: {
    getUrlError(url) {
      const error = getScriptUrlError(url)
      return error ? this.$t(error) : ''
    },
    updateScript(index, changes) {
      this.success = false
      this.scripts = this.scripts.map((script, i) =>
        i === index ? { ...script, ...changes } : script
      )
    },
    addScript() {
      this.scripts = [
        ...this.scripts,
        { type: 'javascript', url: '', load_type: '', crossorigin: '' },
      ]
    },
    removeScript(index) {
      this.scripts = this.scripts.filter((_, i) => i !== index)
    },
    async save() {
      if (this.actionInProgress || this.invalid) {
        return
      }
      this.hideError()
      this.success = false
      this.actionInProgress = true
      try {
        await this.$store.dispatch('application/update', {
          application: this.builder,
          values: {
            custom_code: { css: this.css, js: this.js },
            head_html: this.headHtml,
            scripts: getScriptsPayload(this.scripts),
          },
        })
        this.success = true
      } catch (error) {
        this.handleError(error)
      } finally {
        this.actionInProgress = false
      }
    },
  },
}
</script>
