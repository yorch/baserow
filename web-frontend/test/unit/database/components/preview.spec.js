import { TestApp } from '@baserow/test/helpers/testApp'
import PreviewAny from '@baserow/modules/database/components/preview/PreviewAny'

describe('Preview component', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(() => {
    testApp.afterEach()
  })

  const mountComponent = (props = { mimeType: '', url: '' }, slots = {}) => {
    return testApp.mount(PreviewAny, { propsData: props, slots })
  }

  test('Default preview component', async () => {
    const wrapper = await mountComponent()
    expect(wrapper.element).toMatchSnapshot()
  })

  test('Preview component with default', async () => {
    const wrapper = await mountComponent(undefined, {
      fallback: '<div class="default"/>',
    })
    expect(wrapper.element).toMatchSnapshot()
  })

  test('Image preview component', async () => {
    const wrapper = await mountComponent({
      mimeType: 'image/png',
      url: 'https://baserow.io/logo.png',
    })
    expect(wrapper.element).toMatchSnapshot()
  })

  test('Video preview component', async () => {
    const wrapper = await mountComponent(
      {
        mimeType: 'video/mp4',
        url: 'https://baserow.io/video.mpg',
      },
      {
        fallback: '<div class="default"/>',
      }
    )
    expect(wrapper.element).toMatchSnapshot()
  })

  test('Audio preview component', async () => {
    const wrapper = await mountComponent(
      {
        mimeType: 'audio/mpeg',
        url: 'https://baserow.io/audio.mp3',
      },
      {
        fallback: '<div class="default"/>',
      }
    )
    expect(wrapper.element).toMatchSnapshot()
  })

  test('PDF preview component', async () => {
    const wrapper = await mountComponent(
      {
        mimeType: 'application/pdf',
        url: 'https://baserow.io/file.pdf',
      },
      {
        fallback: '<div class="default"/>',
      }
    )
    expect(wrapper.element).toMatchSnapshot()
    // The PDF is rendered directly, there is no preview type to choose from.
    expect(wrapper.find('.preview__select').exists()).toBe(false)
    expect(wrapper.find('iframe').attributes('src')).toBe(
      'https://baserow.io/file.pdf'
    )

    // Updating the url renders the new file.
    await wrapper.setProps({
      mimeType: 'application/pdf',
      url: 'https://baserow.io/file2.pdf',
    })

    expect(wrapper.element).toMatchSnapshot()
    expect(wrapper.find('iframe').attributes('src')).toBe(
      'https://baserow.io/file2.pdf'
    )
  })
})
