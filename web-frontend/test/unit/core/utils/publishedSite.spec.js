import { describe, expect, test } from 'vitest'

import { isWebFrontendHostname } from '@baserow/modules/core/utils/publishedSite'

const CONFIG = {
  publicWebFrontendUrl: 'https://baserow.io',
  extraPublicWebFrontendHostnames: ['app.baserow.io'],
  builderPreviewUrl: 'https://preview.baserow.io',
}

describe('isWebFrontendHostname', () => {
  test.each([
    ['baserow.io', true],
    ['app.baserow.io', true],
    ['preview.baserow.io', false],
    ['events.baserow.site', false],
    ['www.example.com', false],
  ])('%s is %s', (hostname, expected) => {
    expect(isWebFrontendHostname(hostname, CONFIG)).toBe(expected)
  })

  test('works without extra hostnames', () => {
    const config = { publicWebFrontendUrl: 'http://localhost:3000' }

    expect(isWebFrontendHostname('localhost', config)).toBe(true)
    expect(isWebFrontendHostname('events.localhost', config)).toBe(false)
  })
})
