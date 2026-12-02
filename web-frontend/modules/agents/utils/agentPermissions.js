import { CAPABILITIES, ROLE } from '@baserow/modules/agents/constants'

/** Roles a capability can be given; nobody must never approve. */
export const rolesOf = (capability) =>
  capability === 'approve'
    ? [ROLE.EDITOR, ROLE.ADMIN, ROLE.CUSTOM]
    : [ROLE.EDITOR, ROLE.ADMIN, ROLE.CUSTOM, ROLE.NOBODY]

/**
 * @param {string} role The role of a rule.
 * @param {Array} subjects The people the rule names.
 * @returns {string|null} The key of the problem that keeps the rule from being
 *   saved, or null. A custom rule needs at least one person.
 */
export function agentRuleProblem(role, subjects) {
  if (role === ROLE.CUSTOM && !subjects.length) return 'noSubjects'
  return null
}

/**
 * @param {object} rules The rules by capability as the server describes them.
 * @returns {object} The same rules with every capability present.
 */
export function withAllCapabilities(rules) {
  return Object.fromEntries(
    CAPABILITIES.map((capability) => [
      capability,
      rules?.[capability] || { role: ROLE.EDITOR, subjects: [] },
    ])
  )
}
