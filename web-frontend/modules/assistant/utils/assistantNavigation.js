/**
 * Turns a location of the assistant into a route of the app.
 *
 * @param {object} location What the assistant wants the user to see.
 * @returns {object|null} The route to push, or null for an unknown location.
 */
export function getAssistantRoute(location) {
  switch (location?.type) {
    case 'database-table':
    case 'database-view':
      if (!location.database_id || !location.table_id) return null
      return {
        name: 'database-table',
        params: {
          databaseId: location.database_id,
          tableId: location.table_id,
          ...(location.view_id ? { viewId: location.view_id } : {}),
        },
      }
    case 'application-page':
      if (!location.builder_id || !location.page_id) return null
      return {
        name: 'application-builder-page',
        params: { builderId: location.builder_id, pageId: location.page_id },
      }
    case 'automation-workflow':
      if (!location.automation_id || !location.workflow_id) return null
      return {
        name: 'automation-workflow',
        params: {
          automationId: location.automation_id,
          workflowId: location.workflow_id,
        },
      }
    case 'database-dashboard':
      if (!location.dashboard_id) return null
      return {
        name: 'dashboard-application',
        params: { dashboardId: location.dashboard_id },
      }
    default:
      return null
  }
}

export function navigateToAssistantLocation(router, location) {
  const route = getAssistantRoute(location)
  if (route) router.push(route)
  return !!route
}
