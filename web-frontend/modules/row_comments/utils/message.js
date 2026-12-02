/**
 * Whether a ProseMirror document has nothing to post: no text and no mention.
 * Whitespace only text counts as empty.
 */
export function isEmptyProseMirrorDocument(doc) {
  if (!doc || typeof doc !== 'object') {
    return true
  }
  const hasContent = (node) => {
    if (!node || typeof node !== 'object') return false
    if (node.type === 'mention') return true
    if (node.type === 'text') return (node.text || '').trim().length > 0
    return (node.content || []).some(hasContent)
  }
  return !hasContent(doc)
}
