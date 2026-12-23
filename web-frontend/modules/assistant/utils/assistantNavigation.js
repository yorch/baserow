import ApplicationService from '@baserow/modules/core/services/application'
import { waitFor } from '@baserow/modules/core/utils/queue'

// A busy worker may be running Kuma instead of delivering its broadcast.
const BROADCAST_WAIT_MS = 3000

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

/**
 * The application and the resource in it that the route needs.
 *
 * @param {object} location What the assistant wants the user to see.
 * @returns {{applicationId: number, findTarget: Function}|null} The target.
 */
function getTarget(location) {
  switch (location?.type) {
    case 'database-table':
    case 'database-view':
      if (!location.database_id || !location.table_id) return null
      return {
        applicationId: location.database_id,
        findTarget: (database) =>
          (database.tables || []).find(
            (table) => table.id === location.table_id
          ),
      }
    case 'application-page':
      if (!location.builder_id || !location.page_id) return null
      return {
        applicationId: location.builder_id,
        findTarget: (builder) =>
          (builder.pages || []).find((page) => page.id === location.page_id),
      }
    case 'automation-workflow':
      if (!location.automation_id || !location.workflow_id) return null
      return {
        applicationId: location.automation_id,
        findTarget: (automation) =>
          (automation.workflows || []).find(
            (workflow) => workflow.id === location.workflow_id
          ),
      }
    case 'database-dashboard':
      return location.dashboard_id
        ? {
            applicationId: location.dashboard_id,
            findTarget: (dashboard) => dashboard,
          }
        : null
    default:
      return null
  }
}

/**
 * Waits for the realtime broadcast to bring the application and its resource,
 * then fetches the application once when the broadcast is late.
 *
 * @param {object} store The Vuex store.
 * @param {object} client The API client.
 * @param {object} target What the route needs.
 * @returns {Promise<boolean>} Whether the route can open.
 */
async function waitForTarget(store, client, target) {
  const stored = () => {
    const application = store.getters['application/get'](target.applicationId)
    return Boolean(application && target.findTarget(application))
  }
  try {
    await waitFor(stored, 100, BROADCAST_WAIT_MS)
    return true
  } catch {
    // The broadcast may arrive after the navigation.
  }
  if (!client) return false
  try {
    const { data } = await ApplicationService(client).get(target.applicationId)
    await store.dispatch('application/forceCreate', data)
    return true
  } catch (error) {
    if (!error.handler && !error.response) throw error
    return false
  }
}

/**
 * Opens a location of the assistant once the store has the resources the route
 * needs, and never for an unknown location.
 *
 * @param {object} router The Vue router.
 * @param {object} location What the assistant wants the user to see.
 * @param {object} [options] The store and the API client, when the route needs
 *   an application that may still be on its way through the realtime updates.
 * @returns {Promise<boolean>} Whether a route was pushed.
 */
export async function openAssistantLocation(
  router,
  location,
  { store, client } = {}
) {
  const route = getAssistantRoute(location)
  if (!route) return false
  const target = getTarget(location)
  if (store && target) {
    if (!(await waitForTarget(store, client, target))) return false
  }
  await router.push(route)
  return true
}
