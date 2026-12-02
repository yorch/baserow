import { defineNuxtPlugin } from '#app'

import { AIFieldType } from '@baserow/modules/ai_field/fieldTypes'
import {
  AIFieldTextOutputType,
  AIFieldChoiceOutputType,
} from '@baserow/modules/ai_field/outputTypes'
import { GenerateAIValuesJobType } from '@baserow/modules/ai_field/jobTypes'
import { AIFieldsAIProviderModelFeatureType } from '@baserow/modules/ai_field/aiProviderModelFeatureTypes'
import { GenerateAIValuesFieldContextItemType } from '@baserow/modules/ai_field/fieldContextItemTypes'
import { extendFormulaFieldType } from '@baserow/modules/ai_field/formulaExtension'

export default defineNuxtPlugin({
  name: 'ai_field',
  dependsOn: ['core', 'database'],
  setup(nuxtApp) {
    const { $registry } = nuxtApp
    const context = { app: nuxtApp }

    $registry.registerNamespace('aiFieldOutputType')
    $registry.register('aiFieldOutputType', new AIFieldTextOutputType(context))
    $registry.register(
      'aiFieldOutputType',
      new AIFieldChoiceOutputType(context)
    )

    $registry.register('field', new AIFieldType(context))
    $registry.register('job', new GenerateAIValuesJobType(context))
    $registry.register(
      'aiProviderModelFeature',
      new AIFieldsAIProviderModelFeatureType(context)
    )
    $registry.register(
      'fieldContextItem',
      new GenerateAIValuesFieldContextItemType(context)
    )

    // The formula field form shows a "generate with AI" helper below its input.
    extendFormulaFieldType($registry)
  },
})
