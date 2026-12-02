import { mountSuspended } from '@nuxt/test-utils/runtime'
import { enableAutoUnmount } from '@vue/test-utils'
import { describe, expect, test, vi } from 'vitest'

import HTMLElement from '@baserow/modules/builder_extras/components/elements/HTMLElement.vue'
import CustomCodeSetting from '@baserow/modules/builder_extras/components/settings/CustomCodeSetting.vue'

enableAutoUnmount(afterEach)

describe('HTMLElement', () => {
  const mountComponent = ({
    mode = 'public',
    restricted = false,
    untrusted = false,
    html = '"<p id=\\"x\\">Hello</p>"',
  } = {}) => {
    const page = {}
    const builder = { id: 1, theme: {}, untrusted_content: untrusted }
    return mountSuspended(HTMLElement, {
      props: {
        element: { id: 1, type: 'html', html: { formula: html }, styles: {} },
      },
      global: {
        mocks: {
          $isAuthorCodeRestricted: () => restricted,
          $previewRestrictsAuthorCode: () => restricted,
        },
        provide: {
          workspace: {},
          builder,
          currentPage: page,
          elementPage: page,
          mode,
          applicationContext: { builder, page, mode },
        },
      },
    })
  }

  test('renders the html in the page when the code is not restricted', async () => {
    const wrapper = await mountComponent()
    expect(wrapper.find('.html-element__host').html()).toContain(
      '<p id="x">Hello</p>'
    )
    expect(wrapper.find('iframe').exists()).toBe(false)
  })

  test('renders the html in a sandboxed iframe without scripts when restricted', async () => {
    const wrapper = await mountComponent({ restricted: true })
    const iframe = wrapper.find('iframe')
    expect(iframe.attributes('sandbox')).toBe('allow-same-origin')
    expect(iframe.attributes('srcdoc')).toContain('<p id="x">Hello</p>')
    expect(wrapper.find('.html-element__host').exists()).toBe(false)
  })

  test('the editor always gets the iframe and a hint', async () => {
    const wrapper = await mountComponent({ mode: 'editing' })
    expect(wrapper.find('iframe').attributes('sandbox')).toBe(
      'allow-same-origin'
    )
    expect(wrapper.find('.html-element__hint').exists()).toBe(true)
  })

  test('an untrusted application renders nothing', async () => {
    const wrapper = await mountComponent({ untrusted: true })
    expect(wrapper.find('iframe').exists()).toBe(false)
    expect(wrapper.find('.html-element__host').exists()).toBe(false)
    expect(wrapper.find('.html-element__placeholder').text()).toBe('')

    const editing = await mountComponent({ untrusted: true, mode: 'editing' })
    expect(editing.find('.html-element__placeholder').text()).toBe(
      'iframeElementForm.untrustedContent'
    )
  })

  test('an empty html shows a placeholder in the editor only', async () => {
    const editing = await mountComponent({ mode: 'editing', html: '""' })
    expect(editing.find('.html-element__placeholder').text()).toBe(
      'htmlElement.placeholder'
    )
    const published = await mountComponent({ html: '""' })
    expect(published.find('.html-element__placeholder').text()).toBe('')
  })
})

describe('CustomCodeSetting', () => {
  const mountComponent = (builderValues = {}) => {
    const builder = {
      id: 1,
      untrusted_content: false,
      custom_code: { css: 'body{}', js: 'x()' },
      head_html: '<meta name="a">',
      scripts: [
        {
          id: 1,
          type: 'javascript',
          url: 'https://a.test/a.js',
          load_type: 'defer',
          crossorigin: '',
        },
      ],
      ...builderValues,
    }
    return mountSuspended(CustomCodeSetting, { props: { builder } })
  }

  test('shows the current custom code', async () => {
    const wrapper = await mountComponent()
    const textareas = wrapper.findAll('textarea')
    expect(textareas.map((t) => t.element.value)).toEqual([
      'body{}',
      'x()',
      '<meta name="a">',
    ])
    expect(wrapper.vm.scripts).toHaveLength(1)
  })

  test('saves the custom code through the application store', async () => {
    const wrapper = await mountComponent()
    const dispatch = vi.fn().mockResolvedValue()
    wrapper.vm.$store.dispatch = dispatch

    wrapper.vm.css = 'a{}'
    wrapper.vm.addScript()
    wrapper.vm.updateScript(1, {
      url: 'https://a.test/b.css',
      type: 'stylesheet',
    })
    await wrapper.vm.save()

    expect(dispatch).toHaveBeenCalledWith('application/update', {
      application: expect.objectContaining({ id: 1 }),
      values: {
        custom_code: { css: 'a{}', js: 'x()' },
        head_html: '<meta name="a">',
        scripts: [
          {
            type: 'javascript',
            url: 'https://a.test/a.js',
            load_type: 'defer',
            crossorigin: '',
          },
          {
            type: 'stylesheet',
            url: 'https://a.test/b.css',
            load_type: '',
            crossorigin: '',
          },
        ],
      },
    })
    expect(wrapper.vm.success).toBe(true)
  })

  test('an invalid script url blocks saving', async () => {
    const wrapper = await mountComponent()
    const dispatch = vi.fn().mockResolvedValue()
    wrapper.vm.$store.dispatch = dispatch
    wrapper.vm.updateScript(0, { url: 'javascript:alert(1)' })
    expect(wrapper.vm.invalid).toBe(true)
    await wrapper.vm.save()
    expect(dispatch).not.toHaveBeenCalled()
  })
})
