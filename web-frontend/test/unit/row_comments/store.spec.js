import { TestApp } from '@baserow/test/helpers/testApp'

const doc = (text) => ({
  type: 'doc',
  content: [{ type: 'paragraph', content: [{ type: 'text', text }] }],
})

const comment = (id, overrides = {}) => ({
  id,
  user_id: 1,
  user_type: 'human',
  first_name: 'Author',
  table_id: 10,
  row_id: 100,
  message: doc(`comment ${id}`),
  created_on: `2024-01-01T10:00:0${id}Z`,
  updated_on: `2024-01-01T10:00:0${id}Z`,
  edited: false,
  trashed: false,
  ...overrides,
})

describe('row_comments store', () => {
  let testApp = null
  let store = null

  const openRowInModal = async (metadata = {}) => {
    await store.dispatch('rowModal/open', {
      componentId: 'test',
      tableId: 10,
      id: 100,
      exists: true,
      row: { id: 100, _: { metadata } },
    })
  }
  const rowMetadata = () => store.getters['rowModal/get']('test').row._.metadata

  beforeEach(() => {
    testApp = new TestApp()
    store = testApp.store
    testApp.authenticate({ id: 1, first_name: 'Author' })
  })

  afterEach(() => {
    testApp.afterEach()
  })

  test('fetchRowComments resets the list and loads the first page', async () => {
    testApp.mock
      .onGet('/row_comments/10/100/', { params: { limit: 50, offset: 0 } })
      .reply(200, { count: 2, results: [comment(2), comment(1)] })

    await store.dispatch('row_comments/fetchRowComments', {
      tableId: 10,
      rowId: 100,
    })

    expect(store.getters['row_comments/getLoaded']).toBe(true)
    expect(store.getters['row_comments/getTotalCount']).toBe(2)
    expect(
      store.getters['row_comments/getSortedComments'].map((c) => c.id)
    ).toStrictEqual([2, 1])
  })

  test('the view is only sent when it is set', async () => {
    testApp.mock
      .onGet('/row_comments/10/100/', {
        params: { limit: 50, offset: 0, view: 7 },
      })
      .reply(200, { count: 0, results: [] })
    await store.dispatch('row_comments/fetchRowComments', {
      tableId: 10,
      rowId: 100,
      viewId: 7,
    })
    expect(store.getters['row_comments/getLoaded']).toBe(true)
  })

  test('the next set uses the loaded count as offset and skips duplicates', async () => {
    testApp.mock
      .onGet('/row_comments/10/100/', { params: { limit: 50, offset: 0 } })
      .reply(200, { count: 3, results: [comment(3), comment(2)] })
    testApp.mock
      .onGet('/row_comments/10/100/', { params: { limit: 50, offset: 2 } })
      .reply(200, { count: 3, results: [comment(2), comment(1)] })

    await store.dispatch('row_comments/fetchRowComments', {
      tableId: 10,
      rowId: 100,
    })
    await store.dispatch('row_comments/fetchNextSetOfComments', {
      tableId: 10,
      rowId: 100,
    })

    expect(
      store.getters['row_comments/getSortedComments'].map((c) => c.id)
    ).toStrictEqual([3, 2, 1])
    expect(store.getters['row_comments/getCurrentCount']).toBe(3)
  })

  test('postComment shows a temporary comment and replaces it', async () => {
    await openRowInModal()
    let resolve
    testApp.mock.onPost('/row_comments/10/100/').reply(
      () =>
        new Promise((r) => {
          resolve = () => r([200, comment(5, { message: doc('hi') })])
        })
    )

    const promise = store.dispatch('row_comments/postComment', {
      tableId: 10,
      rowId: 100,
      message: doc('hi'),
    })
    await vi.waitFor(() => expect(resolve).toBeDefined())
    const pending = store.state.row_comments.comments
    expect(pending).toHaveLength(1)
    expect(pending[0].id).toBeLessThan(0)
    expect(pending[0].isTemporary).toBe(true)
    expect(pending[0].first_name).toBe('Author')

    resolve()
    await promise
    const comments = store.state.row_comments.comments
    expect(comments.map((c) => c.id)).toStrictEqual([5])
    expect(store.state.row_comments.totalCount).toBe(1)
    expect(rowMetadata().row_comment_count).toBe(1)
  })

  test('postComment removes the temporary comment on error', async () => {
    testApp.dontFailOnErrorResponses()
    testApp.mock.onPost('/row_comments/10/100/').reply(400, {
      error: 'ERROR_INVALID_COMMENT_MENTION',
      detail: 'x',
    })

    await expect(
      store.dispatch('row_comments/postComment', {
        tableId: 10,
        rowId: 100,
        message: doc('hi'),
      })
    ).rejects.toBeDefined()
    expect(store.state.row_comments.comments).toHaveLength(0)
  })

  test('updateComment is optimistic and rolls back on failure', async () => {
    testApp.dontFailOnErrorResponses()
    testApp.mock
      .onGet('/row_comments/10/100/')
      .reply(200, { count: 1, results: [comment(1)] })
    await store.dispatch('row_comments/fetchRowComments', {
      tableId: 10,
      rowId: 100,
    })
    const original = store.state.row_comments.comments[0]
    const originalMessage = original.message

    testApp.mock.onPatch('/row_comments/10/comment/1/').reply(400, {
      error: 'ERROR_USER_NOT_COMMENT_AUTHOR',
      detail: 'no',
    })
    await expect(
      store.dispatch('row_comments/updateComment', {
        tableId: 10,
        comment: original,
        message: doc('new'),
      })
    ).rejects.toBeDefined()
    expect(store.state.row_comments.comments[0].message).toStrictEqual(
      originalMessage
    )
    expect(store.state.row_comments.comments[0].edited).toBe(false)

    testApp.mock
      .onPatch('/row_comments/10/comment/1/')
      .reply(200, comment(1, { message: doc('new'), edited: true }))
    await store.dispatch('row_comments/updateComment', {
      tableId: 10,
      comment: store.state.row_comments.comments[0],
      message: doc('new'),
    })
    expect(store.state.row_comments.comments[0].message).toStrictEqual(
      doc('new')
    )
    expect(store.state.row_comments.comments[0].edited).toBe(true)
  })

  test('deleteComment trashes it and decrements the row count', async () => {
    await openRowInModal({ row_comment_count: 1 })
    testApp.mock
      .onGet('/row_comments/10/100/')
      .reply(200, { count: 1, results: [comment(1)] })
    await store.dispatch('row_comments/fetchRowComments', {
      tableId: 10,
      rowId: 100,
    })
    testApp.mock
      .onDelete('/row_comments/10/comment/1/')
      .reply(200, comment(1, { message: null, trashed: true }))

    await store.dispatch('row_comments/deleteComment', {
      tableId: 10,
      comment: store.state.row_comments.comments[0],
    })

    expect(store.state.row_comments.comments[0].trashed).toBe(true)
    expect(store.state.row_comments.comments[0].message).toBeNull()
    expect(rowMetadata().row_comment_count).toBeNull()
  })

  test('deleteComment rolls back the comment and the count on failure', async () => {
    testApp.dontFailOnErrorResponses()
    await openRowInModal({ row_comment_count: 2 })
    testApp.mock
      .onGet('/row_comments/10/100/')
      .reply(200, { count: 1, results: [comment(1)] })
    await store.dispatch('row_comments/fetchRowComments', {
      tableId: 10,
      rowId: 100,
    })
    testApp.mock.onDelete('/row_comments/10/comment/1/').reply(500)

    await expect(
      store.dispatch('row_comments/deleteComment', {
        tableId: 10,
        comment: store.state.row_comments.comments[0],
      })
    ).rejects.toBeDefined()

    expect(store.state.row_comments.comments[0].trashed).toBe(false)
    expect(store.state.row_comments.comments[0].message).toStrictEqual(
      doc('comment 1')
    )
    expect(rowMetadata().row_comment_count).toBe(2)
  })

  test('forceCreate only lists comments of the loaded row but always counts', async () => {
    await openRowInModal({ row_comment_count: 1 })
    testApp.mock
      .onGet('/row_comments/10/100/')
      .reply(200, { count: 1, results: [comment(1)] })
    await store.dispatch('row_comments/fetchRowComments', {
      tableId: 10,
      rowId: 100,
    })

    await store.dispatch('row_comments/forceCreate', {
      comment: comment(2, { row_id: 999 }),
    })
    expect(store.state.row_comments.comments).toHaveLength(1)

    await store.dispatch('row_comments/forceCreate', { comment: comment(3) })
    expect(store.state.row_comments.comments.map((c) => c.id)).toStrictEqual([
      1, 3,
    ])
    expect(store.state.row_comments.totalCount).toBe(2)
    expect(rowMetadata().row_comment_count).toBe(2)
  })

  test('forceUpdate adjusts the count when the trashed flag flips', async () => {
    await openRowInModal({ row_comment_count: 1 })
    testApp.mock
      .onGet('/row_comments/10/100/')
      .reply(200, { count: 1, results: [comment(1)] })
    await store.dispatch('row_comments/fetchRowComments', {
      tableId: 10,
      rowId: 100,
    })

    await store.dispatch('row_comments/forceUpdate', {
      comment: comment(1, { message: doc('edited'), edited: true }),
    })
    expect(rowMetadata().row_comment_count).toBe(1)
    expect(store.state.row_comments.comments[0].message).toStrictEqual(
      doc('edited')
    )

    await store.dispatch('row_comments/forceUpdate', {
      comment: comment(1, { message: null, trashed: true }),
      flipped: true,
    })
    expect(rowMetadata().row_comment_count).toBeNull()

    await store.dispatch('row_comments/forceUpdate', {
      comment: comment(1),
      flipped: true,
    })
    expect(rowMetadata().row_comment_count).toBe(1)
  })

  test('updateNotificationMode is optimistic and reverts on error', async () => {
    testApp.dontFailOnErrorResponses()
    await openRowInModal({})
    testApp.mock
      .onPut('/row_comments/10/100/notification-mode/', { mode: 'all' })
      .reply(204)
    await store.dispatch('row_comments/updateNotificationMode', {
      tableId: 10,
      rowId: 100,
      mode: 'all',
    })
    expect(rowMetadata().row_comments_notification_mode).toBe('all')

    testApp.mock
      .onPut('/row_comments/10/100/notification-mode/', { mode: 'mentions' })
      .reply(500)
    await expect(
      store.dispatch('row_comments/updateNotificationMode', {
        tableId: 10,
        rowId: 100,
        mode: 'mentions',
        previousMode: 'all',
      })
    ).rejects.toBeDefined()
    expect(rowMetadata().row_comments_notification_mode).toBe('all')

    await store.dispatch('row_comments/forceUpdateNotificationMode', {
      tableId: 10,
      rowId: 100,
      mode: 'mentions',
    })
    expect(rowMetadata().row_comments_notification_mode).toBe('mentions')
  })
})
