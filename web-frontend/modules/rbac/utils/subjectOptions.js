import { getTeamSubjectKey } from '@baserow/modules/rbac/utils/teamSubjects'

/**
 * Fetches the subjects of the workspace that can be given a role or put in a team,
 * as options of the invite input. A type that fails to load is left out, so that
 * the others can still be picked.
 *
 * @param {Object} app The nuxt app.
 * @param {Object} workspace The workspace the subjects belong to.
 * @param {Function} [filterType] Keeps only the subject types it returns true for.
 * @returns {Promise<{options: Object[], byKey: Object, tabs: Object[]}>}
 */
export async function loadSubjectOptions(
  app,
  workspace,
  filterType = () => true
) {
  const types = app.$registry
    .getOrderedList('subject')
    .filter((type) => type.isEnabled(workspace) && filterType(type))

  const loaded = await Promise.all(
    types.map(async (type) => {
      try {
        const subjects = await type.fetchAssignableSubjects(workspace)
        return subjects.map((subject) => type.getInviteOption(subject))
      } catch (error) {
        return []
      }
    })
  )

  const options = loaded.flat()
  const byKey = Object.fromEntries(
    options.map((option) => [option.key, option])
  )
  const tabs = types.map((type) => ({
    value: type.getType(),
    label: type.getTabDisplayName(),
  }))
  return { options, byKey, tabs }
}

/**
 * The key of the option of the subject of a role assignment or team subject.
 */
export function getOptionKey(item) {
  return getTeamSubjectKey({
    subject_type: item.subject_type,
    subject_id: item.subject_id,
  })
}
