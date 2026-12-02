import { describe, expect, test, vi } from 'vitest'

import {
  getGraphChartData,
  toFiniteNumber,
  toList,
} from '@baserow/modules/builder_extras/utils/graph'
import {
  getCustomCodeHeadEntries,
  getCustomCodeUrl,
  hasCustomCode,
  parseHeadHtml,
} from '@baserow/modules/builder_extras/utils/customCode'
import { fetchHeadHtml } from '@baserow/modules/builder_extras/utils/headHtml'
import {
  getInjectionNameError,
  DEFAULT_CODE,
} from '@baserow/modules/builder_extras/utils/code'
import {
  getScriptUrlError,
  getScriptsPayload,
} from '@baserow/modules/builder_extras/utils/customCodeSetting'
import { runInsertedScripts } from '@baserow/modules/builder_extras/utils/htmlElementScripts'

describe('graph chart data', () => {
  const t = (key, values) => `${key}:${values?.number ?? ''}`

  test('toList and toFiniteNumber coerce resolved values', () => {
    expect(toList(null)).toEqual([])
    expect(toList('')).toEqual([])
    expect(toList('a, b,c')).toEqual(['a', 'b', 'c'])
    expect(toList([1, 2])).toEqual([1, 2])
    expect(toList(4)).toEqual([4])
    expect(toFiniteNumber('3.5')).toBe(3.5)
    expect(toFiniteNumber('')).toBeNull()
    expect(toFiniteNumber('abc')).toBeNull()
    expect(toFiniteNumber(Infinity)).toBeNull()
  })

  test('builds a dataset per series with its type and colour', () => {
    const resolve = (formula) => formula.value
    const data = getGraphChartData({
      resolve,
      t,
      colorVariables: { primary: '#ff0000' },
      element: {
        labels: { value: ['a', 'b'] },
        series: [
          {
            label: { value: 'Revenue' },
            values: { value: ['1', 2] },
            color: '#00ff00',
            chart_type: 'BAR',
          },
          {
            label: { value: '' },
            values: { value: '3,4' },
            color: '',
            chart_type: 'LINE',
          },
        ],
      },
    })
    expect(data.labels).toEqual(['a', 'b'])
    expect(data.datasets).toHaveLength(2)
    expect(data.datasets[0]).toMatchObject({
      type: 'bar',
      label: 'Revenue',
      data: [1, 2],
      backgroundColor: '#00ff00',
    })
    expect(data.datasets[1]).toMatchObject({
      type: 'line',
      label: 'graphElement.series:2',
      data: [3, 4],
    })
    // Without a colour the base palette is used.
    expect(data.datasets[1].backgroundColor).toMatch(/^#/)
  })

  test('drops the series without any value', () => {
    const data = getGraphChartData({
      resolve: (formula) => formula.value,
      t,
      element: {
        labels: { value: 'a,b' },
        series: [
          { label: { value: 'x' }, values: { value: '' } },
          { label: { value: 'y' }, values: { value: 'n/a,n/a' } },
        ],
      },
    })
    expect(data.datasets).toEqual([])
    expect(data.labels).toEqual(['a', 'b'])
  })
})

describe('custom code head entries', () => {
  const builder = {
    id: 7,
    untrusted_content: false,
    custom_code: { css: 'body{}', js: 'x()' },
    scripts: [
      {
        type: 'javascript',
        url: 'https://cdn.test/a.js',
        load_type: 'async',
        crossorigin: 'anonymous',
      },
      { type: 'stylesheet', url: 'https://cdn.test/a.css' },
      { type: 'javascript', url: '' },
    ],
  }

  test('urls depend on the mode', () => {
    expect(
      getCustomCodeUrl({
        backendUrl: 'http://api/',
        builder,
        mode: 'public',
        kind: 'css',
      })
    ).toBe('http://api/api/builder_extras/builder/7/css/public/')
    expect(
      getCustomCodeUrl({
        backendUrl: 'http://api',
        builder,
        mode: 'preview',
        kind: 'js',
      })
    ).toBe('http://api/api/builder/preview/7/custom-code/js/')
  })

  test('adds the css, the scripts and the js', () => {
    const entries = getCustomCodeHeadEntries({
      backendUrl: 'http://api',
      builder,
      mode: 'public',
    })
    expect(entries.link.map((l) => l.href)).toEqual([
      'http://api/api/builder_extras/builder/7/css/public/',
      'https://cdn.test/a.css',
    ])
    expect(entries.script).toHaveLength(2)
    expect(entries.script[0]).toMatchObject({
      src: 'https://cdn.test/a.js',
      async: true,
      crossorigin: 'anonymous',
    })
    expect(entries.script[1].src).toBe(
      'http://api/api/builder_extras/builder/7/js/public/'
    )
  })

  test('only stylesheets are added where author code is restricted', () => {
    const entries = getCustomCodeHeadEntries({
      backendUrl: 'http://api',
      builder,
      mode: 'preview',
      restrictAuthorCode: true,
    })
    expect(entries.link.map((l) => l.href)).toEqual([
      'http://api/api/builder/preview/7/custom-code/css/',
      'https://cdn.test/a.css',
    ])
    expect(entries.script).toBeUndefined()
  })

  test('nothing is added for untrusted content', () => {
    const untrusted = { ...builder, untrusted_content: true }
    expect(
      getCustomCodeHeadEntries({ backendUrl: '', builder: untrusted })
    ).toEqual({})
    expect(hasCustomCode(untrusted)).toBe(false)
    expect(hasCustomCode(builder)).toBe(true)
    expect(hasCustomCode({ id: 1, custom_code: { css: '', js: '' } })).toBe(
      false
    )
  })
})

describe('parseHeadHtml', () => {
  test('keeps the elements that belong in the head', () => {
    const entries = parseHeadHtml(
      `<meta name="robots" content="noindex">
       <link rel="preconnect" href="https://x.test"/>
       <script src="https://x.test/a.js" async></script>
       <script>window.a = 1</script>
       <style>a{color:red}</style>
       <div>ignored</div>`
    )
    expect(entries.meta).toEqual([{ name: 'robots', content: 'noindex' }])
    expect(entries.link).toEqual([
      { rel: 'preconnect', href: 'https://x.test' },
    ])
    expect(entries.script).toEqual([
      { src: 'https://x.test/a.js', async: true },
      { innerHTML: 'window.a = 1' },
    ])
    expect(entries.style).toEqual([{ innerHTML: 'a{color:red}' }])
    expect(entries.noscript).toBeUndefined()
  })

  test('blank input gives nothing', () => {
    expect(parseHeadHtml('')).toEqual({})
    expect(parseHeadHtml(null)).toEqual({})
  })
})

describe('fetchHeadHtml', () => {
  test('returns the html of a published application that has some', async () => {
    const fetcher = vi.fn().mockResolvedValue({ html: '<meta name="a">' })
    const html = await fetchHeadHtml({
      fetcher,
      backendUrl: 'http://api',
      builder: { id: 1, has_head_html: true },
      mode: 'public',
    })
    expect(html).toBe('<meta name="a">')
    expect(fetcher.mock.calls[0][0]).toBe(
      'http://api/api/builder_extras/builder/1/html/public/'
    )
  })

  test('does not request anything without head html or when untrusted', async () => {
    const fetcher = vi.fn()
    for (const builder of [
      { id: 1, has_head_html: false },
      { id: 1, has_head_html: true, untrusted_content: true },
    ]) {
      expect(
        await fetchHeadHtml({
          fetcher,
          backendUrl: '',
          builder,
          mode: 'public',
        })
      ).toBe('')
    }
    expect(fetcher).not.toHaveBeenCalled()
  })

  test('a failing request renders the page without head html', async () => {
    const fetcher = vi.fn().mockRejectedValue(new Error('boom'))
    expect(
      await fetchHeadHtml({
        fetcher,
        backendUrl: '',
        builder: { id: 1 },
        mode: 'preview',
      })
    ).toBe('')
  })
})

describe('code helpers', () => {
  test('injection names must be variable names', () => {
    expect(getInjectionNameError('')).toBe(
      'coreCodeServiceForm.injectionNameRequired'
    )
    expect(getInjectionNameError('1abc')).toBe(
      'coreCodeServiceForm.injectionNameInvalid'
    )
    expect(getInjectionNameError('my-value')).toBe(
      'coreCodeServiceForm.injectionNameInvalid'
    )
    expect(getInjectionNameError('myValue_1')).toBeNull()
    expect(getInjectionNameError('$x')).toBeNull()
  })

  test('the default code defines main', () => {
    expect(DEFAULT_CODE).toContain('function main(context)')
    expect(DEFAULT_CODE).toContain('Hello from Baserow')
  })
})

describe('custom code setting helpers', () => {
  test('script urls must be absolute http urls', () => {
    expect(getScriptUrlError('')).toBe('customCodeSetting.urlRequired')
    expect(getScriptUrlError('/a.js')).toBe('customCodeSetting.urlInvalid')
    expect(getScriptUrlError('javascript:alert(1)')).toBe(
      'customCodeSetting.urlInvalid'
    )
    expect(getScriptUrlError('https://a.test/a.js')).toBeNull()
  })

  test('payload only has the api fields', () => {
    expect(
      getScriptsPayload([
        {
          id: 3,
          type: 'stylesheet',
          url: ' https://a.test/a.css ',
          load_type: 'defer',
          crossorigin: null,
        },
      ])
    ).toEqual([
      {
        type: 'stylesheet',
        url: 'https://a.test/a.css',
        load_type: '',
        crossorigin: '',
      },
    ])
  })
})

describe('runInsertedScripts', () => {
  const render = (html) => {
    const host = document.createElement('div')
    document.body.appendChild(host)
    host.innerHTML = html
    return host
  }

  test('replaces the scripts with fresh copies, in document order', async () => {
    const host = render(
      '<script data-n="1">1</script><p>x</p><script data-n="2" type="module">2</script>'
    )
    const originals = Array.from(host.querySelectorAll('script'))
    await runInsertedScripts(host).promise

    const scripts = Array.from(host.querySelectorAll('script'))
    expect(scripts.map((s) => s.dataset.n)).toEqual(['1', '2'])
    scripts.forEach((script, index) => {
      expect(script).not.toBe(originals[index])
      expect(script.textContent).toBe(originals[index].textContent)
    })
    expect(scripts[1].getAttribute('type')).toBe('module')
    host.remove()
  })

  test('cancelling leaves the scripts that have not run', async () => {
    const host = render(
      '<script data-n="1">1</script><script data-n="2">2</script>'
    )
    const originals = Array.from(host.querySelectorAll('script'))
    const run = runInsertedScripts(host)
    run.cancel()
    await run.promise
    expect(Array.from(host.querySelectorAll('script'))).toEqual(originals)
    host.remove()
  })

  test('a classic external script is replaced with an ordered copy', async () => {
    const host = render(
      '<script src="https://x.test/a.js"></script><script data-n="2">2</script>'
    )
    const [firstOriginal, secondOriginal] = Array.from(
      host.querySelectorAll('script')
    )
    const run = runInsertedScripts(host)
    await Promise.resolve()
    const first = host.querySelectorAll('script')[0]
    expect(first).not.toBe(firstOriginal)
    expect(first.async).toBe(false)
    first.dispatchEvent(new Event('load'))
    await run.promise
    expect(host.querySelectorAll('script')[1]).not.toBe(secondOriginal)
    host.remove()
  })
})
