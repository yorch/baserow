import { describe, expect, test, vi } from 'vitest'
import {
  buildUiContext,
  changedData,
  hasRunningStep,
  assistantIsUsable,
  assistantHasModel,
  runNoticeKey,
} from '@baserow/modules/assistant/utils/assistant'
import {
  getAssistantRoute,
  openAssistantLocation,
} from '@baserow/modules/assistant/utils/assistantNavigation'
import { STEP_STATUS } from '@baserow/modules/core/chatRuns/constants'

describe('assistant availability', () => {
  const workspace = { id: 1, ai_features: { kuma: { is_enabled: true } } }

  test('needs an enabled model', () => {
    expect(assistantHasModel({}, workspace)).toBe(true)
    expect(assistantHasModel({}, { id: 1, ai_features: {} })).toBe(false)
    expect(assistantHasModel({}, null)).toBe(false)
  })

  test('needs the chat permission', () => {
    const allowed = { $hasPermission: vi.fn(() => true) }
    const denied = { $hasPermission: vi.fn(() => false) }
    expect(assistantIsUsable(allowed, workspace)).toBe(true)
    expect(allowed.$hasPermission).toHaveBeenCalledWith(
      'assistant.chat',
      workspace,
      1
    )
    expect(assistantIsUsable(denied, workspace)).toBe(false)
    expect(assistantIsUsable(allowed, null)).toBe(false)
  })
})

describe('runNoticeKey', () => {
  test('completed runs have no notice', () => {
    expect(runNoticeKey('completed', '')).toBeNull()
  })
  test('maps cancelled and failed runs', () => {
    expect(runNoticeKey('cancelled', '')).toBe('assistant.runStopped')
    expect(runNoticeKey('failed', 'interrupted')).toBe(
      'assistant.runErrorInterrupted'
    )
    expect(runNoticeKey('failed', 'model_unavailable')).toBe(
      'assistant.runErrorModelUnavailable'
    )
    expect(runNoticeKey('failed', 'unknown')).toBe('assistant.runErrorFailed')
  })
})

describe('steps', () => {
  test('detects a running step', () => {
    expect(hasRunningStep([{ status: STEP_STATUS.RUNNING }])).toBe(true)
    expect(hasRunningStep([{ status: STEP_STATUS.DONE }])).toBe(false)
    expect(hasRunningStep(undefined)).toBe(false)
  })
  test('detects changed data of finished steps only', () => {
    expect(
      changedData({
        steps: [{ changes_data: true, status: STEP_STATUS.DONE }],
      })
    ).toBe(true)
    expect(
      changedData({
        steps: [{ changes_data: true, status: STEP_STATUS.RUNNING }],
      })
    ).toBe(false)
    expect(changedData({})).toBe(false)
  })
})

describe('buildUiContext', () => {
  const store = (selected) => ({
    getters: {
      'workspace/getSelected': selected.workspace,
      'application/getSelected': selected.application || {},
      'table/getSelected': selected.table || {},
      'view/getSelected': selected.view || {},
    },
  })

  test('is null without a workspace', () => {
    expect(buildUiContext(store({ workspace: {} }))).toBeNull()
  })

  test('describes what the user looks at', () => {
    const context = buildUiContext(
      store({
        workspace: { id: 1, name: 'W' },
        application: { id: 2, name: 'DB', type: 'database' },
        table: { id: 3, name: 'T' },
        view: { id: 4, name: 'V', type: 'grid' },
      })
    )
    expect(context.workspace).toEqual({ id: 1, name: 'W' })
    expect(context.database).toEqual({ id: '2', name: 'DB' })
    expect(context.table).toEqual({ id: 3, name: 'T' })
    expect(context.view).toEqual({ id: 4, name: 'V', type: 'grid' })
  })
})

describe('assistant navigation', () => {
  test('routes a table and view', () => {
    expect(
      getAssistantRoute({
        type: 'database-view',
        database_id: 1,
        table_id: 2,
        view_id: 3,
      })
    ).toEqual({
      name: 'database-table',
      params: { databaseId: 1, tableId: 2, viewId: 3 },
    })
  })

  test('ignores incomplete or unknown locations', () => {
    expect(
      getAssistantRoute({ type: 'database-table', table_id: 2 })
    ).toBeNull()
    expect(getAssistantRoute({ type: 'nope' })).toBeNull()
    expect(getAssistantRoute(null)).toBeNull()
  })

  test('pushes only known routes', async () => {
    const router = { push: vi.fn() }
    expect(
      await openAssistantLocation(router, {
        type: 'database-dashboard',
        dashboard_id: 5,
      })
    ).toBe(true)
    expect(router.push).toHaveBeenCalledOnce()
    expect(await openAssistantLocation(router, { type: 'x' })).toBe(false)
    expect(router.push).toHaveBeenCalledOnce()
  })
})
