import { BuilderExtrasPlugin } from '@baserow/modules/builder_extras/plugins'
import {
  CoreCodeServiceType,
  CoreXLSFileReaderServiceType,
} from '@baserow/modules/builder_extras/serviceTypes'
import {
  CoreCodeWorkflowActionType,
  CoreXLSFileReaderWorkflowActionType,
} from '@baserow/modules/builder_extras/workflowActionTypes'
import {
  CoreCodeActionNodeType,
  CoreXLSFileReaderActionNodeType,
} from '@baserow/modules/builder_extras/nodeTypes'
import {
  FileInputElementType,
  GraphElementType,
  HTMLElementType,
} from '@baserow/modules/builder_extras/elementTypes'
import { CustomCodeBuilderSettingsType } from '@baserow/modules/builder_extras/builderSettingTypes'
import {
  HEAD_HTML_STATE_KEY,
  fetchHeadHtml,
  parseHeadHtml,
} from '@baserow/modules/builder_extras/utils/headHtml'
import { RowsEnterViewWebhookEventType } from '@baserow/modules/builder_extras/webhookEventTypes'

export default defineNuxtPlugin({
  name: 'builder_extras',
  dependsOn: ['core', 'store', 'database', 'builder', 'automation'],
  setup(nuxtApp) {
    const { $registry } = nuxtApp
    const context = { app: nuxtApp }

    $registry.register('plugin', new BuilderExtrasPlugin(context))

    $registry.register('service', new CoreCodeServiceType(context))
    $registry.register('service', new CoreXLSFileReaderServiceType(context))

    $registry.register(
      'workflowAction',
      new CoreCodeWorkflowActionType(context)
    )
    $registry.register(
      'workflowAction',
      new CoreXLSFileReaderWorkflowActionType(context)
    )

    $registry.register('node', new CoreCodeActionNodeType(context))
    $registry.register('node', new CoreXLSFileReaderActionNodeType(context))

    $registry.register('element', new HTMLElementType(context))
    $registry.register('element', new GraphElementType(context))
    $registry.register('element', new FileInputElementType(context))

    $registry.register(
      'builderSettings',
      new CustomCodeBuilderSettingsType(context)
    )

    $registry.register(
      'webhookEvent',
      new RowsEnterViewWebhookEventType(context)
    )

    // The custom head HTML must be part of the server rendered page. It's fetched
    // while rendering, kept in the payload and added to the head on both sides.
    const addHeadHtml = (html) => {
      const entries = parseHeadHtml(html)
      if (Object.keys(entries).length > 0) {
        nuxtApp.runWithContext(() => useHead(entries))
      }
    }
    if (import.meta.server) {
      nuxtApp.hook('builder:render', async ({ builder, mode }) => {
        // The head HTML can hold scripts, which must not run where they could act
        // as the logged-in user.
        const isRestricted = nuxtApp.$isAuthorCodeRestricted
        if (typeof isRestricted !== 'function' || isRestricted()) {
          return
        }
        const config = useRuntimeConfig()
        const headers = nuxtApp.runWithContext(() =>
          useRequestHeaders(['cookie'])
        )
        const html = await fetchHeadHtml({
          fetcher: $fetch,
          backendUrl:
            config.privateBackendUrl || config.public.publicBackendUrl,
          builder,
          mode,
          headers,
        })
        nuxtApp.runWithContext(() => {
          useState(HEAD_HTML_STATE_KEY).value = html
        })
        addHeadHtml(html)
      })
    } else {
      addHeadHtml(nuxtApp.payload.state?.[`$s${HEAD_HTML_STATE_KEY}`])
    }
  },
})
