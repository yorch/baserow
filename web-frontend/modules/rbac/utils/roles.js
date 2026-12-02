/**
 * Keeps the visible roles that can be given on the scope type to the subject
 * type. A role that doesn't restrict its scope types or subject types, because
 * the list is `null`, is kept.
 */
export function filterRoles(
  roles,
  { scopeType = null, subjectType = null } = {}
) {
  return (roles || []).filter((role) => {
    if (!role.isVisible) {
      return false
    }
    if (
      scopeType !== null &&
      Array.isArray(role.allowedScopeTypes) &&
      !role.allowedScopeTypes.includes(scopeType)
    ) {
      return false
    }
    if (
      subjectType !== null &&
      Array.isArray(role.allowedSubjectTypes) &&
      !role.allowedSubjectTypes.includes(subjectType)
    ) {
      return false
    }
    return true
  })
}
