import { tableExporterTypes } from '@baserow/modules/export_types/tableExporterTypes'

export default defineNuxtPlugin({
  name: 'export_types',
  dependsOn: ['core', 'database'],
  setup(nuxtApp) {
    const context = { app: nuxtApp }

    for (const ExporterType of tableExporterTypes) {
      nuxtApp.$registry.register('exporter', new ExporterType(context))
    }
  },
})
