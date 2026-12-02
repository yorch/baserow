export const SCOPE_WORKSPACE = 'workspace'
export const SCOPE_ADMIN = 'admin'

/**
 * The scope of a tool or group. Older backends don't send one, and everything
 * they list belongs to a workspace.
 */
export function scopeOf(item) {
  return item?.scope || SCOPE_WORKSPACE
}

/**
 * The tools of one scope. Workspace endpoints and instance administration
 * (staff only) never mix, so a picker only ever shows one of them.
 */
export function toolsForScope(tools, scope) {
  return tools.filter((tool) => scopeOf(tool) === scope)
}

/**
 * The tool groups of one scope.
 */
export function groupsForScope(groups, scope) {
  return groups.filter((group) => scopeOf(group) === scope)
}

/**
 * The tools listed under one of the groups, the only ones the user can pick.
 */
export function listedTools(tools, groups) {
  const listed = new Set(groups.map((group) => group.type))
  return tools.filter((tool) => listed.has(tool.group))
}

/**
 * Names of the tools in `grant`, in the order the API listed the tools.
 */
export function grantedToolNames(tools, grant) {
  return tools.map((tool) => tool.name).filter((name) => grant.includes(name))
}

/**
 * Names of the tools the "Read only" preset picks: the read-only tools in a
 * group with `read_only_preset`, in the listed order.
 */
export function readOnlyToolNames(tools, groups) {
  const preset = new Set(
    groups.filter((group) => group.read_only_preset).map((group) => group.type)
  )
  return tools
    .filter((tool) => preset.has(tool.group) && tool.read_only)
    .map((tool) => tool.name)
}
