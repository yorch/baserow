import { beforeAll, describe, expect, test, vi } from 'vitest'
import { PersonalViewOwnershipType } from '@baserow/modules/view_features/viewOwnershipTypes'
import {
  OPERATIONS_ALLOWED_ON_OWN_VIEW,
  ViewOwnershipPermissionManagerType,
} from '@baserow/modules/view_features/permissionManagerTypes'
import {
  BackgroundColorViewDecoratorType,
  LeftBorderColorViewDecoratorType,
} from '@baserow/modules/view_features/viewDecorators'
import {
  ConditionalColorValueProviderType,
  SingleSelectColorValueProviderType,
} from '@baserow/modules/view_features/decoratorValueProviders'
import { FormViewSurveyModeType } from '@baserow/modules/view_features/formViewModeTypes'
import FormViewModeSurvey from '@baserow/modules/view_features/components/form/FormViewModeSurvey'
import FormViewModePreviewSurvey from '@baserow/modules/view_features/components/form/FormViewModePreviewSurvey'

const i18n = { t: (key) => key }

function makeApp(extra = {}) {
  return { $i18n: i18n, ...extra }
}

describe('PersonalViewOwnershipType', () => {
  test('describes itself', () => {
    const type = new PersonalViewOwnershipType({ app: makeApp() })
    expect(type.getType()).toBe('personal')
    expect(type.getName()).toBe('viewOwnershipType.personal')
    expect(type.getDescription()).toBe('viewOwnershipType.personalDescription')
    expect(type.getIconClass()).toBe('iconoir-user')
    // Listed before the collaborative views, which have the default of 50.
    expect(type.getListViewTypeSort()).toBe(40)
    expect(type.getChangeOwnershipTypeMenuItemComponent()).not.toBeNull()
  })

  test('is compatible with every view type', () => {
    const type = new PersonalViewOwnershipType({ app: makeApp() })
    expect(type.isCompatibleWithViewType({ type: 'form' })).toBe(true)
  })

  test('creating depends on the permission to use personal views', () => {
    const $hasPermission = vi.fn().mockReturnValue(true)
    const type = new PersonalViewOwnershipType({
      app: makeApp({ $hasPermission }),
    })
    const table = { id: 1 }

    expect(type.userCanTryCreate(table, 5)).toBe(true)
    expect($hasPermission).toHaveBeenCalledWith(
      'database.table.create_and_use_personal_view',
      table,
      5
    )

    $hasPermission.mockReturnValue(false)
    expect(type.userCanTryCreate(table, 5)).toBe(false)
  })
})

describe('ViewOwnershipPermissionManagerType', () => {
  const manager = new ViewOwnershipPermissionManagerType({
    app: { $store: { getters: { 'auth/getUserId': 1 } } },
  })

  test('the owner is allowed on a personal view', () => {
    const view = { ownership_type: 'personal', owned_by_id: 1 }
    for (const operation of OPERATIONS_ALLOWED_ON_OWN_VIEW) {
      expect(manager.hasPermission({}, operation, view, 1)).toBe(true)
    }
  })

  test('somebody else is denied on a personal view', () => {
    const view = { ownership_type: 'personal', owned_by_id: 2 }
    expect(
      manager.hasPermission({}, 'database.table.view.update', view, 1)
    ).toBe(false)
  })

  test('has no opinion about other views, operations or contexts', () => {
    const collaborative = { ownership_type: 'collaborative', owned_by_id: 2 }
    const personal = { ownership_type: 'personal', owned_by_id: 1 }
    expect(
      manager.hasPermission({}, 'database.table.view.update', collaborative, 1)
    ).toBeNull()
    expect(
      manager.hasPermission(
        {},
        'database.table.view.update_public',
        personal,
        1
      )
    ).toBeNull()
    expect(
      manager.hasPermission({}, 'database.table.view.update', undefined, 1)
    ).toBeNull()
  })
})

describe('row coloring decorator types', () => {
  function makeDecorator(Type, isPublic = false) {
    return new Type({
      app: makeApp({
        $store: { getters: { 'page/view/public/getIsPublic': isPublic } },
      }),
    })
  }

  test.each([
    [LeftBorderColorViewDecoratorType, 'left_border_color', 'first_cell'],
    [BackgroundColorViewDecoratorType, 'background_color', 'wrapper'],
  ])('%o describes itself', (Type, type, place) => {
    const decorator = makeDecorator(Type)
    expect(decorator.getType()).toBe(type)
    expect(decorator.getPlace()).toBe(place)
    expect(decorator.getComponent(1)).toBeTruthy()
    expect(decorator.getImage()).toBeTruthy()
  })

  test.each([
    LeftBorderColorViewDecoratorType,
    BackgroundColorViewDecoratorType,
  ])(
    '%o is compatible with views that can be decorated, but not publicly',
    (Type) => {
      for (const type of [
        'grid',
        'gallery',
        'kanban',
        'calendar',
        'timeline',
      ]) {
        expect(makeDecorator(Type).isCompatible({ type })).toBe(true)
        expect(makeDecorator(Type, true).isCompatible({ type })).toBe(false)
      }
      expect(makeDecorator(Type).isCompatible({ type: 'form' })).toBe(false)
    }
  )

  test('a view only has one decoration of each type', () => {
    const decorator = makeDecorator(LeftBorderColorViewDecoratorType)
    expect(decorator.canAdd({ view: { decorations: [] } })).toEqual([true])
    expect(
      decorator.canAdd({
        view: { decorations: [{ type: 'background_color' }] },
      })
    ).toEqual([true])
    expect(
      decorator.canAdd({
        view: { decorations: [{ type: 'left_border_color' }] },
      })
    ).toEqual([false, 'viewDecoratorType.onlyOneDecoratorPerView'])
  })
})

describe('SingleSelectColorValueProviderType', () => {
  const provider = new SingleSelectColorValueProviderType({ app: makeApp() })

  test('is compatible with both color decorators', () => {
    expect(
      provider.isCompatible(new LeftBorderColorViewDecoratorType({}))
    ).toBe(true)
    expect(
      provider.isCompatible(new BackgroundColorViewDecoratorType({}))
    ).toBe(true)
  })

  test('returns the color of the selected option', () => {
    const options = { field_id: 3 }
    expect(
      provider.getValue({
        options,
        fields: [],
        row: { id: 1, field_3: { id: 9, value: 'A', color: 'dark-red' } },
      })
    ).toBe('dark-red')
    expect(
      provider.getValue({ options, fields: [], row: { id: 1, field_3: null } })
    ).toBe('')
    expect(provider.getValue({ options, fields: [], row: { id: 1 } })).toBe('')
  })

  test('the default configuration picks the first single select field', () => {
    expect(
      provider.getDefaultConfiguration({
        fields: [
          { id: 1, type: 'text' },
          { id: 2, type: 'single_select' },
          { id: 3, type: 'single_select' },
        ],
      })
    ).toEqual({ field_id: 2 })
    expect(
      provider.getDefaultConfiguration({ fields: [{ id: 1, type: 'text' }] })
    ).toEqual({ field_id: null })
  })
})

describe('ConditionalColorValueProviderType', () => {
  let app
  let provider
  beforeAll(() => {
    app = useNuxtApp()
    provider = new ConditionalColorValueProviderType({ app })
  })
  const fields = [
    { id: 1, type: 'text', name: 'Name' },
    { id: 2, type: 'number', name: 'Amount' },
  ]
  const filter = (id, field, type, value, group = null) => ({
    id,
    field,
    type,
    value,
    group,
  })

  test('is compatible with both color decorators', () => {
    expect(
      provider.isCompatible(new LeftBorderColorViewDecoratorType({}))
    ).toBe(true)
    expect(
      provider.isCompatible(new BackgroundColorViewDecoratorType({}))
    ).toBe(true)
  })

  test('the first color of which the conditions match wins', () => {
    const options = {
      colors: [
        {
          id: 'a',
          color: 'red',
          operator: 'AND',
          filters: [filter('f1', 1, 'equal', 'Apple')],
          filter_groups: [],
        },
        {
          id: 'b',
          color: 'blue',
          operator: 'AND',
          filters: [filter('f2', 2, 'higher_than', '5')],
          filter_groups: [],
        },
        { id: 'c', color: 'green', operator: 'AND', filters: [] },
      ],
    }
    const value = (row) => provider.getValue({ options, fields, row })

    expect(value({ id: 1, field_1: 'Apple', field_2: '10' })).toBe('red')
    expect(value({ id: 2, field_1: 'Pear', field_2: '10' })).toBe('blue')
    // The color without conditions always matches.
    expect(value({ id: 3, field_1: 'Pear', field_2: '1' })).toBe('green')
  })

  test('the operator decides if all or one of the conditions must match', () => {
    const filters = [
      filter('f1', 1, 'equal', 'Apple'),
      filter('f2', 2, 'higher_than', '5'),
    ]
    const value = (operator, row) =>
      provider.getValue({
        options: {
          colors: [{ id: 'a', color: 'red', operator, filters }],
        },
        fields,
        row,
      })
    const row = { id: 1, field_1: 'Apple', field_2: '1' }

    expect(value('AND', row)).toBe('')
    expect(value('OR', row)).toBe('red')
  })

  test('filter groups are taken into account', () => {
    const options = {
      colors: [
        {
          id: 'a',
          color: 'red',
          operator: 'AND',
          filters: [
            filter('f1', 1, 'equal', 'Apple'),
            filter('f2', 2, 'higher_than', '5', 'g1'),
            filter('f3', 2, 'lower_than', '0', 'g1'),
          ],
          filter_groups: [{ id: 'g1', filter_type: 'OR', parent_group: null }],
        },
      ],
    }
    const value = (row) => provider.getValue({ options, fields, row })

    expect(value({ id: 1, field_1: 'Apple', field_2: '10' })).toBe('red')
    expect(value({ id: 1, field_1: 'Apple', field_2: '-1' })).toBe('red')
    expect(value({ id: 1, field_1: 'Apple', field_2: '3' })).toBe('')
  })

  test('rows that are not stored yet are never colored', () => {
    const options = { colors: [{ id: 'a', color: 'red', filters: [] }] }
    expect(provider.getValue({ options, fields, row: { id: -1 } })).toBe('')
    expect(provider.getValue({ options, fields, row: {} })).toBe('')
    expect(provider.getValue({ options, fields, row: { id: 5 } })).toBe('red')
  })

  test('conditions that can not be evaluated never match', () => {
    const options = {
      colors: [
        {
          id: 'a',
          color: 'red',
          operator: 'AND',
          filters: [
            filter('f1', 99, 'equal', 'x'),
            filter('f2', null, null, ''),
          ],
        },
      ],
    }
    expect(
      provider.getValue({ options, fields, row: { id: 1, field_1: 'x' } })
    ).toBe('')
  })

  test('default configurations', () => {
    const color = ConditionalColorValueProviderType.getDefaultColorConf(['red'])
    expect(color).toMatchObject({ operator: 'AND', filters: [] })
    expect(color.id).toBeTruthy()
    expect(color.color).not.toBe('red')

    expect(provider.getDefaultConfiguration({ fields })).toMatchObject({
      default: null,
      colors: [{ operator: 'AND', filters: [] }],
    })

    const group = ConditionalColorValueProviderType.getDefaultFilterGroupConf(
      'g1',
      'g0'
    )
    expect(group).toEqual({ id: 'g1', filter_type: 'AND', parent_group: 'g0' })
    expect(
      ConditionalColorValueProviderType.getDefaultFilterGroupConf().id
    ).toBeTruthy()

    const defaultFilter =
      ConditionalColorValueProviderType.getDefaultFilterConf(app.$registry, {
        fields,
        filterGroupId: 'g1',
      })
    expect(defaultFilter).toMatchObject({
      field: 1,
      value: '',
      group: 'g1',
      preload_values: {},
    })
    expect(defaultFilter.id).toBeTruthy()
    expect(defaultFilter.type).toBeTruthy()

    expect(
      ConditionalColorValueProviderType.getDefaultFilterConf(app.$registry, {
        fields: [],
      })
    ).toMatchObject({ field: null, type: null })
  })
})

describe('FormViewSurveyModeType', () => {
  test('describes itself', () => {
    const type = new FormViewSurveyModeType({ app: makeApp() })
    expect(type.getType()).toBe('survey')
    expect(type.getName()).toBe('formViewModeType.survey')
    expect(type.getDescription()).toBe('formViewModeType.surveyDescription')
    expect(type.getIconClass()).toBe('iconoir-reports')
    expect(type.getFormComponent()).toBe(FormViewModeSurvey)
    expect(type.getPreviewComponent()).toBe(FormViewModePreviewSurvey)
  })
})

describe('registration', () => {
  test('everything is registered in the registry of the app', () => {
    const { $registry } = useNuxtApp()
    expect($registry.get('viewOwnershipType', 'personal')).toBeTruthy()
    expect($registry.get('permissionManager', 'view_ownership')).toBeTruthy()
    expect($registry.get('formViewMode', 'survey')).toBeTruthy()
    expect($registry.get('viewDecorator', 'left_border_color')).toBeTruthy()
    expect($registry.get('viewDecorator', 'background_color')).toBeTruthy()
    expect(
      $registry.get('decoratorValueProvider', 'single_select_color')
    ).toBeTruthy()
    expect(
      $registry.get('decoratorValueProvider', 'conditional_color')
    ).toBeTruthy()
  })
})
