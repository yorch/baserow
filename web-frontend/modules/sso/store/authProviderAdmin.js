import authProviderAdminService from '@baserow/modules/sso/services/authProviderAdmin'

export const state = () => ({
  // The provider types of the instance, keyed by their type name.
  items: {},
  nextProviderId: null,
})

export const mutations = {
  SET_ITEMS(state, items) {
    state.items = items
  },
  SET_NEXT_PROVIDER_ID(state, nextProviderId) {
    state.nextProviderId = nextProviderId
  },
  ADD_PROVIDER(state, { type, authProvider }) {
    state.items[type].authProviders.push(authProvider)
  },
  UPDATE_PROVIDER(state, { type, authProvider }) {
    const providers = state.items[type].authProviders
    const index = providers.findIndex(({ id }) => id === authProvider.id)
    if (index !== -1) {
      providers[index] = { ...providers[index], ...authProvider }
    }
  },
  DELETE_PROVIDER(state, { type, authProviderId }) {
    const item = state.items[type]
    item.authProviders = item.authProviders.filter(
      ({ id }) => id !== authProviderId
    )
  },
}

export const actions = {
  async fetchAll({ commit }) {
    const { $client, $registry } = this
    const { data } = await authProviderAdminService($client).fetchAll()

    const items = {}
    for (const authProviderType of data.auth_provider_types) {
      if (!$registry.exists('authProvider', authProviderType.type)) {
        continue
      }
      items[authProviderType.type] = $registry
        .get('authProvider', authProviderType.type)
        .populate(authProviderType)
    }
    commit('SET_ITEMS', items)
    return items
  },
  async fetchNextProviderId({ commit }) {
    const { $client } = this
    const { data } =
      await authProviderAdminService($client).fetchNextProviderId()
    commit('SET_NEXT_PROVIDER_ID', data.next_provider_id)
    return data.next_provider_id
  },
  async create({ commit, dispatch }, { type, values }) {
    const { $client } = this
    const { data } = await authProviderAdminService($client).create(
      type,
      values
    )
    commit('ADD_PROVIDER', { type, authProvider: data })
    await dispatch('fetchNextProviderId')
    return data
  },
  async update({ commit }, { authProvider, values }) {
    const { $client } = this
    const { data } = await authProviderAdminService($client).update(
      authProvider.id,
      values
    )
    commit('UPDATE_PROVIDER', {
      type: authProvider.type,
      authProvider: { ...data, id: authProvider.id },
    })
    return data
  },
  async setEnabled({ dispatch }, { authProvider, enabled }) {
    return await dispatch('update', { authProvider, values: { enabled } })
  },
  async delete({ commit, dispatch }, authProvider) {
    const { $client } = this
    await authProviderAdminService($client).delete(authProvider.id)
    commit('DELETE_PROVIDER', {
      type: authProvider.type,
      authProviderId: authProvider.id,
    })
    await dispatch('fetchNextProviderId')
  },
}

export const getters = {
  getType: (state) => (type) => state.items[type],
  getAll: (state) => {
    return Object.values(state.items).sort((a, b) => a.order - b.order)
  },
  getNextProviderId: (state) => state.nextProviderId,
  /**
   * Whether at most one provider of the instance is enabled. The last enabled
   * provider can't be disabled or removed.
   */
  isOneProviderEnabled: (state) => {
    let enabled = 0
    for (const item of Object.values(state.items)) {
      enabled += item.authProviders.filter(({ enabled }) => enabled).length
    }
    return enabled <= 1
  },
}

export default {
  namespaced: true,
  state,
  getters,
  actions,
  mutations,
}
