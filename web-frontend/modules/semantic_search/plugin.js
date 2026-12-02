import { defineNuxtPlugin } from '#app'

import { semanticSearchFieldTypes } from '@baserow/modules/semantic_search/semanticSearchFieldTypes'
import { SemanticSearchFieldFormAdvancedSettingType } from '@baserow/modules/semantic_search/fieldFormAdvancedSettingTypes'
import { LocalBaserowSemanticSearchServiceType } from '@baserow/modules/semantic_search/serviceTypes'
import { LocalBaserowSemanticSearchActionNodeType } from '@baserow/modules/semantic_search/nodeTypes'
import { SemanticSearchToolPresentationType } from '@baserow/modules/semantic_search/toolPresentationTypes'

export default defineNuxtPlugin({
  name: 'semantic_search',
  dependsOn: ['core', 'database', 'automation'],
  setup(nuxtApp) {
    const { $registry, $clientErrorMap, $i18n } = nuxtApp
    const context = { app: nuxtApp }

    $registry.registerNamespace('semanticSearchFieldType')
    for (const SemanticSearchFieldType of semanticSearchFieldTypes) {
      $registry.register(
        'semanticSearchFieldType',
        new SemanticSearchFieldType(context)
      )
    }

    $registry.register(
      'fieldFormAdvancedSetting',
      new SemanticSearchFieldFormAdvancedSettingType(context)
    )
    $registry.register(
      'service',
      new LocalBaserowSemanticSearchServiceType(context)
    )
    $registry.register(
      'node',
      new LocalBaserowSemanticSearchActionNodeType(context)
    )
    $registry.register(
      'toolPresentation',
      new SemanticSearchToolPresentationType(context)
    )

    $clientErrorMap.setError(
      'ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE',
      $i18n.t('semanticSearchFieldSetting.label'),
      $i18n.t('semanticSearchFieldSetting.unavailable')
    )
    $clientErrorMap.setError(
      'ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED',
      $i18n.t('semanticSearchFieldSetting.label'),
      $i18n.t('semanticSearchFieldSetting.incompatible')
    )
  },
})
