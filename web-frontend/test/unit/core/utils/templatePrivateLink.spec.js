import { describe, expect, test } from 'vitest'

import { addPrivateLinkTokenHeader } from '@baserow/modules/core/utils/templatePrivateLink'

const TOKEN = 'a'.repeat(64)

describe('addPrivateLinkTokenHeader', () => {
  test.each([
    ['template-private-link', TOKEN, TOKEN],
    ['template', TOKEN, undefined],
    ['template-private-link', TOKEN.toUpperCase(), undefined],
  ])('on %s with %s sends %s', (name, token, expected) => {
    const nuxtApp = {
      $router: { currentRoute: { value: { name, params: { token } } } },
    }

    const config = addPrivateLinkTokenHeader(nuxtApp)({ headers: {} })

    expect(config.headers['Baserow-Template-Authorization']).toBe(expected)
  })

  test('keeps the token of a link opened before', () => {
    const nuxtApp = {
      $router: {
        currentRoute: {
          value: { name: 'template-private-link', params: { token: TOKEN } },
        },
      },
    }
    const before = 'b'.repeat(64)

    const config = addPrivateLinkTokenHeader(nuxtApp)({
      headers: { 'Baserow-Template-Authorization': before },
    })

    expect(config.headers['Baserow-Template-Authorization']).toBe(before)
  })
})
