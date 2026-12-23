<template>
  <div class="html-element" :class="{ 'html-element__editor': isEditMode }">
    <p v-if="builder.untrusted_content" class="html-element__placeholder">
      {{ isEditMode ? $t('iframeElementForm.untrustedContent') : '' }}
    </p>
    <p v-else-if="!resolvedHtml" class="html-element__placeholder">
      {{ isEditMode ? $t('htmlElement.placeholder') : '' }}
    </p>
    <template v-else-if="useIframe">
      <client-only>
        <iframe
          ref="iframe"
          class="html-element__iframe"
          :title="$t('htmlElement.previewTitle')"
          sandbox="allow-same-origin"
          :srcdoc="srcdoc"
          :style="{ height: `${iframeHeight}px` }"
          @load="onIframeLoad"
        />
        <template #placeholder>
          <div
            class="loading-spinner html-element__loading"
            :style="{ height: `${MIN_IFRAME_HEIGHT}px` }"
          />
        </template>
      </client-only>
      <ElementPreviewHint
        v-if="isEditMode"
        class="html-element__hint"
        :message="authorCodeEditorHint"
      />
    </template>
    <div
      v-else
      ref="host"
      v-html-content="resolvedHtml"
      class="html-element__host"
    />
  </div>
</template>

<script>
import ElementPreviewHint from '@baserow/modules/builder/components/elements/ElementPreviewHint'
import element from '@baserow/modules/builder/mixins/element'
import { ensureString } from '@baserow/modules/core/utils/validator'
import { runEmbeddedScripts } from '@baserow/modules/builder_extras/utils/htmlElementScripts'

const MIN_IFRAME_HEIGHT = 48
const MAX_IFRAME_HEIGHT = 600

export default {
  name: 'HTMLElement',
  components: { ElementPreviewHint },
  mixins: [element],
  props: {
    /**
     * @type {Object}
     * @property {Object} html - The formula of the HTML to display.
     */
    element: {
      type: Object,
      required: true,
    },
  },
  data() {
    return {
      iframeHeight: MIN_IFRAME_HEIGHT,
      inheritedStyle: '',
      scriptRun: null,
      resizeObserver: null,
    }
  },
  computed: {
    MIN_IFRAME_HEIGHT() {
      return MIN_IFRAME_HEIGHT
    },
    resolvedHtml() {
      return ensureString(this.resolveFormula(this.element.html)).trim()
    },
    /**
     * The HTML is written by the editors of the application, so wherever it could
     * act as the logged-in user, and in the editor, it only gets a document without
     * scripts of its own.
     */
    useIframe() {
      return this.isEditMode || this.isAuthorCodeRestricted
    },
    srcdoc() {
      return `<!doctype html><html><head><style>${this.inheritedStyle}</style></head><body>${this.resolvedHtml}</body></html>`
    },
  },
  directives: {
    // SSR renders no HTML of the element: the host gets its markup when it is
    // mounted, so there is one insertion and one run of its scripts.
    htmlContent: {
      mounted(el, binding) {
        if (binding.value !== binding.oldValue) {
          el.innerHTML = binding.value || ''
          binding.instance?.runScripts()
        }
      },
      updated(el, binding) {
        if (binding.value !== binding.oldValue) {
          el.innerHTML = binding.value || ''
          binding.instance?.runScripts()
        }
      },
    },
  },
  mounted() {
    this.inheritedStyle = this.getInheritedStyle()
  },
  beforeUnmount() {
    this.cancelScripts()
    this.resizeObserver?.disconnect()
  },
  methods: {
    /**
     * The font, the colors and the CSS custom properties of the page, so the HTML
     * in the iframe looks like it's part of the page.
     */
    getInheritedStyle() {
      const host = this.$el
      if (!host || typeof window === 'undefined') {
        return ''
      }
      const computed = window.getComputedStyle(host)
      const variables = Array.from(
        window.getComputedStyle(document.documentElement)
      )
        .filter((name) => name.startsWith('--'))
        .map(
          (name) =>
            `${name}:${window
              .getComputedStyle(document.documentElement)
              .getPropertyValue(name)};`
        )
        .join('')
      return (
        `:root{${variables}}` +
        `body{margin:0;font-family:${computed.fontFamily};` +
        `font-size:${computed.fontSize};color:${computed.color};}`
      )
    },
    cancelScripts() {
      this.scriptRun?.cancel()
      this.scriptRun = null
    },
    /**
     * The scripts of the HTML only run in the public and preview pages, one run at
     * a time, so a newer rendering cancels the scripts that were still waiting.
     */
    runScripts() {
      this.cancelScripts()
      if (this.useIframe || this.isEditMode || !this.$refs.host) {
        return
      }
      this.scriptRun = runEmbeddedScripts(this.$refs.host)
    },
    onIframeLoad() {
      const iframe = this.$refs.iframe
      const body = iframe?.contentDocument?.body
      if (!body) {
        return
      }
      const update = () => {
        // The body, not the document: the document is at least as tall as the
        // frame, so short content would keep the frame at its previous height.
        const height = Math.ceil(
          Math.max(body.scrollHeight, body.getBoundingClientRect().height)
        )
        this.iframeHeight = Math.min(
          MAX_IFRAME_HEIGHT,
          Math.max(MIN_IFRAME_HEIGHT, height)
        )
      }
      update()
      this.resizeObserver?.disconnect()
      if (typeof ResizeObserver !== 'undefined') {
        this.resizeObserver = new ResizeObserver(update)
        this.resizeObserver.observe(body)
      }
    },
  },
}
</script>
