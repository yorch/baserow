import GuidedTourVideoModal from '@baserow/modules/core/components/guidedTour/GuidedTourVideoModal'
import { TestApp } from '@baserow/test/helpers/testApp'

describe('GuidedTourVideoModal component', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(() => {
    testApp.afterEach()
  })

  const mountAndShow = async (videos) => {
    const wrapper = await testApp.mount(GuidedTourVideoModal, {
      props: { videos },
    })
    await wrapper.vm.show(0)
    await wrapper.vm.$nextTick()
    return wrapper
  }

  const thumbnails = (wrapper) =>
    wrapper.findAll('.guided-tour-video-modal__thumbnail')

  // The mixin hides the modal in a `setTimeout`, so wait for it to run.
  const waitForHide = () => new Promise((resolve) => setTimeout(resolve))

  test('no navigation is shown with a single video', async () => {
    const wrapper = await mountAndShow(['abc'])
    expect(wrapper.find('.guided-tour-video-modal__nav').exists()).toBe(false)
    expect(thumbnails(wrapper).length).toBe(0)
  })

  test('no iframe is rendered before the modal is shown', async () => {
    const wrapper = await testApp.mount(GuidedTourVideoModal, {
      props: { videos: ['abc'] },
    })
    expect(wrapper.find('iframe').exists()).toBe(false)
  })

  test('showing the modal renders a youtube-nocookie iframe', async () => {
    const wrapper = await mountAndShow(['abc'])
    const src = wrapper.find('iframe').attributes('src')
    expect(src).toMatch(/^https:\/\/www\.youtube-nocookie\.com\/embed\/abc\?/)
    expect(document.querySelector('script[src*="iframe_api"]')).toBeNull()
  })

  test('the next button plays the next video', async () => {
    const wrapper = await mountAndShow(['abc', 'def'])

    await wrapper.find('.guided-tour-video-modal__nav--next').trigger('click')

    expect(wrapper.find('iframe').attributes('src')).toContain('/embed/def')
    expect(
      thumbnails(wrapper)[1].classes(
        'guided-tour-video-modal__thumbnail--active'
      )
    ).toBe(true)
  })

  test('the navigation does not wrap around', async () => {
    const wrapper = await mountAndShow(['abc', 'def'])

    expect(
      wrapper
        .find('.guided-tour-video-modal__nav--previous')
        .classes('guided-tour-video-modal__nav--disabled')
    ).toBe(true)

    await wrapper.find('.guided-tour-video-modal__nav--next').trigger('click')

    expect(
      wrapper
        .find('.guided-tour-video-modal__nav--next')
        .classes('guided-tour-video-modal__nav--disabled')
    ).toBe(true)
  })

  test('closing removes the iframe so the video stops playing', async () => {
    const wrapper = await mountAndShow(['abc'])

    await wrapper.find('.guided-tour-video-modal__close').trigger('click')
    await waitForHide()

    expect(wrapper.find('iframe').exists()).toBe(false)
  })

  // The modal must only hide on `click` because hiding on `mousedown` makes the
  // browser select the text of the page below.
  const clickOn = async (wrapper, selector) => {
    const element = wrapper.find(selector)
    await element.trigger('mousedown')
    await element.trigger('click')
  }

  test('clicking next to the video closes the modal', async () => {
    const wrapper = await mountAndShow(['abc'])

    await clickOn(wrapper, '.guided-tour-video-modal__body')
    await waitForHide()

    expect(wrapper.find('iframe').exists()).toBe(false)
  })

  test('clicks do not reach the page, keeping open context menus open', async () => {
    const wrapper = await mountAndShow(['abc', 'def'])
    const onBodyClick = vi.fn()
    document.body.addEventListener('click', onBodyClick)

    await clickOn(wrapper, '.guided-tour-video-modal__close')
    await clickOn(wrapper, '.guided-tour-video-modal__nav--next')
    await clickOn(wrapper, '.guided-tour-video-modal__body')

    document.body.removeEventListener('click', onBodyClick)
    expect(onBodyClick).not.toHaveBeenCalled()
  })

  test('clicking the video or a button does not close the modal', async () => {
    const wrapper = await mountAndShow(['abc', 'def'])

    await clickOn(wrapper, '.guided-tour-video-modal__player')
    await clickOn(wrapper, '.guided-tour-video-modal__nav--next')

    expect(wrapper.find('iframe').exists()).toBe(true)
  })
})
