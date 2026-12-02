export const SUBJECT_ROLE_ASSIGNMENTS_PAGE_SIZE = 10

/**
 * Appends a page of role assignments to the ones already loaded, without listing
 * a scope twice when a page overlaps with the previous one.
 */
export function appendRoleAssignments(loaded, page) {
  const known = new Set(loaded.map(roleAssignmentKey))
  return [
    ...loaded,
    ...page.filter((item) => !known.has(roleAssignmentKey(item))),
  ]
}

export function roleAssignmentKey(item) {
  return `${item.scope_type}:${item.scope_id}`
}

/**
 * How many roles still have to be loaded, to label the "show more" button.
 */
export function getRemainingCount(count, loaded) {
  return Math.max(count - loaded.length, 0)
}

/**
 * How many roles the next click on "show more" loads.
 */
export function getNextPageSize(remaining) {
  return Math.min(remaining, SUBJECT_ROLE_ASSIGNMENTS_PAGE_SIZE)
}

/**
 * Where the scope of a role assignment lives, from the outermost parent to the
 * innermost, like `Sales / Customers`. The backend lists the parents that way.
 */
export function getRoleAssignmentPath(item) {
  return (item.parents || []).map(({ name }) => name).join(' / ')
}
