import { isEmptyProseMirrorDocument } from '@baserow/modules/row_comments/utils/message'

const para = (...content) => ({
  type: 'doc',
  content: [{ type: 'paragraph', content }],
})

describe('isEmptyProseMirrorDocument', () => {
  test('missing or invalid documents are empty', () => {
    expect(isEmptyProseMirrorDocument(null)).toBe(true)
    expect(isEmptyProseMirrorDocument(undefined)).toBe(true)
    expect(isEmptyProseMirrorDocument('text')).toBe(true)
    expect(isEmptyProseMirrorDocument({ type: 'doc' })).toBe(true)
  })

  test('whitespace only text is empty', () => {
    expect(isEmptyProseMirrorDocument(para({ type: 'text', text: '  ' }))).toBe(
      true
    )
    expect(isEmptyProseMirrorDocument(para())).toBe(true)
  })

  test('text is not empty', () => {
    expect(
      isEmptyProseMirrorDocument(para({ type: 'text', text: ' hi ' }))
    ).toBe(false)
  })

  test('a mention alone is not empty', () => {
    expect(
      isEmptyProseMirrorDocument(para({ type: 'mention', attrs: { id: 1 } }))
    ).toBe(false)
  })
})
