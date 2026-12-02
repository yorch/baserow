import { TestApp } from '@baserow/test/helpers/testApp'
import AddElementCard from '@baserow/modules/builder/components/elements/AddElementCard'

let testApp
beforeEach(() => {
  testApp = new TestApp()
})
afterEach(async () => {
  await testApp.afterEach()
})

const mountCard = (isDisallowedReason) =>
  testApp.mount(AddElementCard, {
    props: {
      workspace: { id: 1 },
      builder: { id: 2 },
      page: { id: 3 },
      elementType: {
        name: 'Chart',
        description: 'Display a chart',
        image: '',
        isDisallowedReason: () => isDisallowedReason,
      },
    },
  })

describe('AddElementCard', () => {
  test('does not select an element that is not allowed here', async () => {
    const wrapper = await mountCard('Not allowed here')

    expect(wrapper.attributes('aria-disabled')).toBe('true')
    await wrapper.trigger('click')

    expect(wrapper.emitted('click')).toBeUndefined()
  })

  test('selects an element that is allowed here', async () => {
    const wrapper = await mountCard('')

    expect(wrapper.attributes('aria-disabled')).toBe('false')
    await wrapper.trigger('click')

    expect(wrapper.emitted('click')).toHaveLength(1)
  })
})
