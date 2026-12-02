import { describe, expect, test, vi, beforeEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'

const patch = vi.fn()
const notifyIf = vi.fn()

vi.mock('#app', async (importOriginal) => ({
  ...(await importOriginal()),
  useNuxtApp: () => ({ $client: { patch } }),
}))
vi.mock('@baserow/modules/core/utils/error', async (importOriginal) => ({
  ...(await importOriginal()),
  notifyIf,
}))

const { default: PremiumDashboardShareOptions } =
  await import('@baserow/modules/dashboard_charts/components/PremiumDashboardShareOptions.vue')

const SwitchInput = {
  props: ['value'],
  emits: ['input'],
  template:
    '<button class="switch" :data-value="value" @click="$emit(\'input\', !value)"><slot /></button>',
}

const mountOptions = (dashboard) =>
  mount(PremiumDashboardShareOptions, {
    props: { dashboard },
    global: {
      components: { SwitchInput },
      mocks: { $t: (key) => key },
    },
  })

describe('PremiumDashboardShareOptions', () => {
  beforeEach(() => {
    patch.mockReset()
    notifyIf.mockReset()
  })

  test('the switch is on when the logo is hidden', () => {
    const wrapper = mountOptions({ id: 1, show_logo: false })
    expect(wrapper.find('.switch').attributes('data-value')).toBe('true')
    expect(wrapper.text()).toContain('premiumDashboardShareOptions.hideLogo')
  })

  test('toggling saves the attribute and updates the dashboard', async () => {
    patch.mockResolvedValue({ data: {} })
    const wrapper = mountOptions({ id: 7, show_logo: true })
    await wrapper.find('.switch').trigger('click')
    await flushPromises()
    expect(patch).toHaveBeenCalledWith('/dashboard/7/premium/', {
      show_logo: false,
    })
    expect(wrapper.emitted('update-dashboard')).toEqual([
      [{ show_logo: false }],
    ])
  })

  test('rolls back and notifies when the backend refuses', async () => {
    const error = new Error('refused')
    patch.mockRejectedValue(error)
    const wrapper = mountOptions({ id: 7, show_logo: true })
    await wrapper.find('.switch').trigger('click')
    await flushPromises()
    expect(wrapper.emitted('update-dashboard')).toEqual([
      [{ show_logo: false }],
      [{ show_logo: true }],
    ])
    expect(notifyIf).toHaveBeenCalledWith(error, 'application')
  })
})
