import { FormViewSurveyModeType } from '@baserow/modules/view_features/formViewModeTypes'
import { PersonalViewOwnershipType } from '@baserow/modules/view_features/viewOwnershipTypes'
import { ViewOwnershipPermissionManagerType } from '@baserow/modules/view_features/permissionManagerTypes'
import {
  BackgroundColorViewDecoratorType,
  LeftBorderColorViewDecoratorType,
} from '@baserow/modules/view_features/viewDecorators'
import {
  ConditionalColorValueProviderType,
  SingleSelectColorValueProviderType,
} from '@baserow/modules/view_features/decoratorValueProviders'

export default defineNuxtPlugin({
  name: 'view_features',
  dependsOn: ['core', 'database'],
  setup(nuxtApp) {
    const context = { app: nuxtApp }
    const { $registry } = nuxtApp

    $registry.register(
      'permissionManager',
      new ViewOwnershipPermissionManagerType(context)
    )

    $registry.register(
      'viewOwnershipType',
      new PersonalViewOwnershipType(context)
    )

    $registry.register('formViewMode', new FormViewSurveyModeType(context))

    $registry.register(
      'viewDecorator',
      new LeftBorderColorViewDecoratorType(context)
    )
    $registry.register(
      'viewDecorator',
      new BackgroundColorViewDecoratorType(context)
    )
    $registry.register(
      'decoratorValueProvider',
      new SingleSelectColorValueProviderType(context)
    )
    $registry.register(
      'decoratorValueProvider',
      new ConditionalColorValueProviderType(context)
    )
  },
})
