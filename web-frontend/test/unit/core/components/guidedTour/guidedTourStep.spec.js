import GuidedTourStep from '@baserow/modules/core/components/guidedTour/GuidedTourStep'
import { TestApp } from '@baserow/test/helpers/testApp'

describe('GuidedTourStep component', () => {
  let testApp = null

  beforeEach(() => {
    testApp = new TestApp()
  })

  afterEach(() => {
    testApp.afterEach()
  })

  const mountComponent = ({ props = {} } = {}) => {
    return testApp.mount(GuidedTourStep, {
      props: {
        position: 'center',
        step: 1,
        totalSteps: 2,
        title: 'Title',
        content: 'Content',
        ...props,
      },
    })
  }

  test('no close button is shown if the step is not stoppable', async () => {
    const wrapper = await mountComponent()
    expect(wrapper.find('.guided-tour-step__close').exists()).toBe(false)
  })

  test('clicking the close button of a stoppable step emits stop', async () => {
    const wrapper = await mountComponent({ props: { stoppable: true } })

    await wrapper.find('.guided-tour-step__close').trigger('click')

    expect(wrapper.emitted('stop')).toHaveLength(1)
  })

  test('no video is shown if the step has none', async () => {
    const wrapper = await mountComponent()
    expect(wrapper.find('.guided-tour-step__video').exists()).toBe(false)
  })

  test('a video shows a play button without contacting YouTube', async () => {
    const wrapper = await mountComponent({
      props: { videos: ['abc', 'def'] },
    })
    expect(wrapper.find('.guided-tour-step__video-thumbnail').exists()).toBe(
      true
    )
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('iframe').exists()).toBe(false)
    expect(wrapper.find('.guided-tour-step__academy').attributes().href).toBe(
      'https://academy.baserow.io/'
    )
  })
})
