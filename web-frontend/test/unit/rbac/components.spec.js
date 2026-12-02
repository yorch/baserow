import { describe, expect, test } from 'vitest'
import { mount } from '@vue/test-utils'
import HighestRoleField from '@baserow/modules/rbac/components/members/HighestRoleField'
import TeamRoleField from '@baserow/modules/rbac/components/teams/TeamRoleField'

const components = import.meta.glob('../../../modules/rbac/**/*.vue', {
  eager: true,
})

describe('components of the rbac module', () => {
  test('all compile and export a component', () => {
    const names = Object.keys(components)
    expect(names.length).toBeGreaterThanOrEqual(20)
    for (const name of names) {
      expect(Boolean(components[name].default)).toBe(true)
    }
  })

  test('the role of a team is shown as a badge', () => {
    const wrapper = mount(TeamRoleField, {
      props: {
        row: { default_role: 'EDITOR' },
        column: {
          additionalProps: {
            roles: [{ uid: 'EDITOR', name: 'Editor', icon: 'iconoir-edit' }],
          },
        },
      },
      global: { stubs: { Badge: { template: '<span><slot /></span>' } } },
    })
    expect(wrapper.text()).toBe('Editor')
  })

  test('the highest role falls back to nothing without a role', () => {
    const wrapper = mount(HighestRoleField, {
      props: { row: { highest_role_uid: null }, column: {} },
    })
    expect(wrapper.text()).toBe('')
  })
})
