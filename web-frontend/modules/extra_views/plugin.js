import { defineNuxtPlugin } from '#app'
import {
  KanbanViewType,
  CalendarViewType,
  TimelineViewType,
} from '@baserow/modules/extra_views/viewTypes'
import kanbanStore from '@baserow/modules/extra_views/store/kanban'
import calendarStore from '@baserow/modules/extra_views/store/calendar'
import timelineStore from '@baserow/modules/extra_views/store/timeline'

export default defineNuxtPlugin({
  name: 'extra_views',
  dependsOn: ['database', 'database-store'],
  setup(nuxtApp) {
    const { $registry, $store } = nuxtApp
    const context = { app: nuxtApp }

    // Other modules (e.g. date dependency) can register overlays rendered on top of
    // the timeline rows by registering a `TimelineFieldRuleType` in this namespace.
    $registry.registerNamespace('timelineFieldRules')

    $registry.register('view', new KanbanViewType(context))
    $registry.register('view', new CalendarViewType(context))
    $registry.register('view', new TimelineViewType(context))

    for (const prefix of ['page', 'template']) {
      $store.registerModuleNuxtSafe(`${prefix}/view/kanban`, kanbanStore)
      $store.registerModuleNuxtSafe(`${prefix}/view/calendar`, calendarStore)
      $store.registerModuleNuxtSafe(`${prefix}/view/timeline`, timelineStore)
    }
  },
})
