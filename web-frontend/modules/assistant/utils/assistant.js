import { STEP_STATUS } from '@baserow/modules/core/chatRuns/constants'

export const ASSISTANT_OPERATION = 'assistant.chat'

const PANEL_OPEN_KEY = 'baserow.assistant.panelOpen'
const LAST_CHAT_KEY = 'baserow.assistant.lastChat'
const TAB_ID_KEY = 'baserow.assistant.tabId'

/** Whether an AI model serves the assistant of the workspace. */
export function assistantHasModel(app, workspace) {
  return !!workspace?.ai_features?.kuma?.is_enabled
}

/** Whether the user may chat with the assistant in the workspace. */
export function assistantIsUsable(app, workspace) {
  return (
    !!workspace &&
    assistantHasModel(app, workspace) &&
    app.$hasPermission(ASSISTANT_OPERATION, workspace, workspace.id)
  )
}

/** Whether a stop was asked for and the run has not ended yet. */
export function isStopping(follower) {
  return !!follower && !follower.finished && !!follower.view?.cancelRequested
}

/**
 * The notice key of a run that did not complete, or null.
 *
 * @param {string} status The status of the run.
 * @param {string} errorCode Why it failed, if it did.
 */
export function runNoticeKey(status, errorCode) {
  if (status === 'cancelled') return 'assistant.runStopped'
  if (status !== 'failed') return null
  const keys = {
    interrupted: 'assistant.runErrorInterrupted',
    not_started: 'assistant.runErrorNotStarted',
    timeout: 'assistant.runErrorTimeout',
    persist_failed: 'assistant.runErrorPersistFailed',
    model_unavailable: 'assistant.runErrorModelUnavailable',
    access_lost: 'assistant.runErrorAccessLost',
  }
  return keys[errorCode] || 'assistant.runErrorFailed'
}

/** The steps that show as running while the run lasts. */
export function hasRunningStep(steps) {
  return (steps || []).some((step) => step.status === STEP_STATUS.RUNNING)
}

/** Whether any step of the answer changed data, so it may be undone. */
export function changedData(message) {
  return (message?.steps || []).some(
    (step) => step.changes_data && step.status === STEP_STATUS.DONE
  )
}

function storage() {
  try {
    return typeof window === 'undefined' ? null : window.localStorage
  } catch {
    return null
  }
}

/** Whether this browser had the panel open, or null when it never said. */
export function readPanelOpen() {
  const value = storage()?.getItem(PANEL_OPEN_KEY)
  if (value === null || value === undefined) return null
  return value === 'true'
}

export function writePanelOpen(open) {
  storage()?.setItem(PANEL_OPEN_KEY, String(open))
}

export function readLastChat(workspaceId) {
  return storage()?.getItem(`${LAST_CHAT_KEY}.${workspaceId}`) || null
}

export function writeLastChat(workspaceId, chatUuid) {
  if (chatUuid) storage()?.setItem(`${LAST_CHAT_KEY}.${workspaceId}`, chatUuid)
  else storage()?.removeItem(`${LAST_CHAT_KEY}.${workspaceId}`)
}

let memoryTabId = null

/** An id for this browser tab, so only the tab that asked follows navigation. */
function readStoredTabId() {
  try {
    return window.sessionStorage.getItem(TAB_ID_KEY)
  } catch {
    return null
  }
}

function writeStoredTabId(id) {
  try {
    if (id) {
      window.sessionStorage.setItem(TAB_ID_KEY, id)
    } else {
      window.sessionStorage.removeItem(TAB_ID_KEY)
    }
  } catch {
    // Without session storage, the id lives as long as the page does.
  }
}

if (typeof window !== 'undefined') {
  // A duplicated tab copies sessionStorage, so the id is kept in memory and only
  // stored when this page goes away: a reload or a nav back keeps it, while a
  // tab duplicated meanwhile starts with its own.
  memoryTabId = readStoredTabId() || memoryTabId
  writeStoredTabId(null)
  window.addEventListener('pagehide', () => writeStoredTabId(memoryTabId))
}

export function getTabId() {
  if (memoryTabId) return memoryTabId
  memoryTabId = readStoredTabId() || crypto.randomUUID()
  writeStoredTabId(null)
  return memoryTabId
}

/**
 * What the user looks at, for the assistant to act in context.
 *
 * @param {object} store The Vuex store.
 * @returns {object|null} The UI context, or null without a selected workspace.
 */
export function buildUiContext(store) {
  const workspace = store.getters['workspace/getSelected']
  if (!workspace?.id) return null
  const context = {
    workspace: { id: workspace.id, name: workspace.name },
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
  }
  const application = store.getters['application/getSelected']
  if (application?.id) {
    const reference = { id: String(application.id), name: application.name }
    context.application = reference
    if (application.type === 'database') context.database = reference
    if (application.type === 'automation') context.automation = reference
    if (application.type === 'dashboard') context.dashboard = reference
    if (application.type === 'agent') context.agent = reference
  }
  const table = store.getters['table/getSelected']
  if (table?.id) context.table = { id: table.id, name: table.name }
  const view = store.getters['view/getSelected']
  if (view?.id) context.view = { id: view.id, name: view.name, type: view.type }
  return context
}
