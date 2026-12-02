import { defineNuxtPlugin } from '#app'
import { DateDependencyPlugin } from '@baserow/modules/date_dependency/plugins'
import { DateDependencyFieldContextItemType } from '@baserow/modules/date_dependency/fieldContextItemTypes'
import { DateDependencyTimelineFieldRuleType } from '@baserow/modules/date_dependency/timelineFieldRuleTypes'

export default defineNuxtPlugin({
  name: 'date_dependency',
  dependsOn: ['core', 'database', 'database-store', 'extra_views'],
  setup(nuxtApp) {
    const { $registry } = nuxtApp
    const context = { app: nuxtApp }

    $registry.register('plugin', new DateDependencyPlugin(context))
    $registry.register(
      'fieldContextItem',
      new DateDependencyFieldContextItemType(context)
    )
    $registry.register(
      'timelineFieldRules',
      new DateDependencyTimelineFieldRuleType(context)
    )
  },
})
