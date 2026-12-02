import { useNuxtApp } from '#app'

describe('semanticSearchFieldType registry', () => {
  let registry = null

  beforeEach(() => {
    registry = useNuxtApp().$registry
  })

  const isCompatible = (field) =>
    registry.get('semanticSearchFieldType', field.type).isCompatible(field)

  test('registers the types with text values', () => {
    expect(
      Object.keys(registry.getAll('semanticSearchFieldType')).sort()
    ).toStrictEqual(
      [
        'ai',
        'email',
        'formula',
        'long_text',
        'lookup',
        'phone_number',
        'rollup',
        'text',
        'url',
      ].sort()
    )
  })

  test('text-like types are always compatible', () => {
    for (const type of ['text', 'long_text', 'url', 'email', 'phone_number']) {
      expect(isCompatible({ type })).toBe(true)
    }
  })

  test.each(['formula', 'lookup', 'rollup'])(
    '%s is compatible with text results and an unknown result',
    (type) => {
      // The backend decides when the type isn't known yet.
      expect(isCompatible({ type })).toBe(true)
      expect(isCompatible({ type, formula_type: null })).toBe(true)
      for (const formula_type of ['text', 'char', 'url']) {
        expect(isCompatible({ type, formula_type })).toBe(true)
      }
      expect(isCompatible({ type, formula_type: 'number' })).toBe(false)
      expect(isCompatible({ type, formula_type: 'boolean' })).toBe(false)
    }
  )

  test('arrays are compatible through their item type', () => {
    const field = { type: 'lookup', formula_type: 'array' }
    expect(isCompatible({ ...field, array_formula_type: 'text' })).toBe(true)
    expect(isCompatible({ ...field, array_formula_type: 'url' })).toBe(true)
    expect(isCompatible({ ...field, array_formula_type: 'number' })).toBe(false)
    expect(isCompatible(field)).toBe(true)
  })

  test('an AI field is compatible with a text output only', () => {
    expect(isCompatible({ type: 'ai' })).toBe(true)
    expect(isCompatible({ type: 'ai', ai_output_type: 'text' })).toBe(true)
    expect(isCompatible({ type: 'ai', ai_output_type: 'choice' })).toBe(false)
  })

  test('other field types are not registered', () => {
    expect(registry.exists('semanticSearchFieldType', 'number')).toBe(false)
    expect(registry.exists('semanticSearchFieldType', 'single_select')).toBe(
      false
    )
  })

  test('the field setting is an advanced setting of the field form', () => {
    expect(registry.exists('fieldFormAdvancedSetting', 'semantic_search')).toBe(
      true
    )
  })
})
