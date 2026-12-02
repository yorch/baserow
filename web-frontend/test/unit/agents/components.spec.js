import { describe, expect, test } from 'vitest'
import { mountSuspended } from '@nuxt/test-utils/runtime'

import AgentPermissionRule from '@baserow/modules/agents/components/AgentPermissionRule'
import AgentCopyField from '@baserow/modules/agents/components/AgentCopyField'

const person = (id, name) => ({
  subject_type: 'auth.User',
  subject_id: id,
  subject: { id, name, email: `${name}@test.com` },
})

describe('AgentPermissionRule', () => {
  const mountRule = (rule, props = {}) =>
    mountSuspended(AgentPermissionRule, {
      props: {
        capability: 'chat',
        rule,
        editable: true,
        searchPeople: async () => ({ data: [] }),
        ...props,
      },
    })

  test('a custom rule lists its people and saves a removal', async () => {
    const wrapper = await mountRule({
      role: 'CUSTOM',
      subjects: [person(1, 'Ann'), person(2, 'Bob')],
    })

    expect(wrapper.text()).toContain('Ann')
    expect(wrapper.text()).toContain('Bob')
    await wrapper
      .find('.agent-permission-rule__subject button')
      .trigger('click')

    expect(wrapper.emitted('save')[0][0]).toEqual({
      role: 'CUSTOM',
      subjects: [person(2, 'Bob')],
    })
  })

  test('the people are hidden for other roles', async () => {
    const wrapper = await mountRule({ role: 'EDITOR', subjects: [] })

    expect(wrapper.find('.agent-permission-rule__people').exists()).toBe(false)
  })

  test('a custom rule without people shows what is missing', async () => {
    const wrapper = await mountRule({ role: 'CUSTOM', subjects: [] })

    expect(wrapper.find('.agent-permission-rule__problem').exists()).toBe(true)
  })
})

describe('AgentCopyField', () => {
  test('shows the value to copy', async () => {
    const wrapper = await mountSuspended(AgentCopyField, {
      props: { label: 'Link', value: 'https://example.com/x' },
    })

    expect(wrapper.find('input').element.value).toBe('https://example.com/x')
  })
})
