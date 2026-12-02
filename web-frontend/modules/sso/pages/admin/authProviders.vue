<template>
  <div class="layout__col-2-scroll layout__col-2-scroll--white-background">
    <main class="auth-provider-admin">
      <header class="auth-provider-admin__header">
        <h1>{{ $t('authProviders.title') }}</h1>
        <div v-if="canCreateProviders">
          <Button
            icon="iconoir-plus"
            @click="createContext.toggle($event.currentTarget)"
          >
            {{ $t('authProviders.addProvider') }}
          </Button>
          <CreateAuthProviderContext
            ref="createContext"
            :auth-provider-types="creatableTypes"
            @select="openCreateModal"
          />
        </div>
      </header>

      <div v-if="loading" class="auth-provider-admin__skeleton">
        <SkeletonBlock v-for="i in 3" :key="i" :height="48" />
      </div>
      <p v-else-if="!hasProviders" class="auth-provider-admin__empty">
        {{ $t('authProviders.noProviders') }}
      </p>
      <div v-else class="auth-provider-admin__list">
        <template v-for="item in items" :key="item.type">
          <component
            :is="item.listComponent"
            v-if="item.listComponent"
            :auth-provider-type="item"
            :auth-providers="item.authProviders"
            @edit="openUpdateModal"
            @delete="openDeleteModal"
          />
        </template>
      </div>

      <CreateAuthProviderModal
        v-if="creating"
        ref="createModal"
        :auth-provider-type="creating"
        :auth-providers="authProvidersPerType"
        @hidden="creating = null"
      />
      <UpdateAuthProviderModal
        v-if="editing"
        ref="updateModal"
        :auth-provider="editing"
        :auth-providers="authProvidersPerType"
        @hidden="editing = null"
      />
      <DeleteAuthProviderModal
        v-if="deleting"
        ref="deleteModal"
        :auth-provider="deleting"
        @hidden="deleting = null"
      />
    </main>
  </div>
</template>

<script setup>
import { computed, nextTick, onMounted, ref } from 'vue'
import { useHead } from '#imports'
import { useNuxtApp } from '#app'
import CreateAuthProviderContext from '@baserow/modules/sso/components/admin/CreateAuthProviderContext'
import CreateAuthProviderModal from '@baserow/modules/sso/components/admin/CreateAuthProviderModal'
import UpdateAuthProviderModal from '@baserow/modules/sso/components/admin/UpdateAuthProviderModal'
import DeleteAuthProviderModal from '@baserow/modules/sso/components/admin/DeleteAuthProviderModal'

definePageMeta({
  layout: 'app',
  middleware: ['staff'],
})

const { $store, $registry, $i18n } = useNuxtApp()
useHead({ title: $i18n.t('authProviders.title') })

const loading = ref(true)
const creating = ref(null)
const editing = ref(null)
const deleting = ref(null)
const createContext = ref(null)
const createModal = ref(null)
const updateModal = ref(null)
const deleteModal = ref(null)

const items = computed(() =>
  $store.getters['authProviderAdmin/getAll']
    .filter((item) => item.hasAdminSettings)
    .map((item) => ({
      ...item,
      listComponent: $registry
        .get('authProvider', item.type)
        .getAdminListComponent(),
    }))
)

const authProvidersPerType = computed(() =>
  Object.fromEntries(
    $store.getters['authProviderAdmin/getAll'].map((item) => [
      item.type,
      item.authProviders,
    ])
  )
)

const creatableTypes = computed(() =>
  items.value.filter(
    (item) =>
      item.canCreateNewProviders &&
      item.type !== 'password' &&
      $registry
        .get('authProvider', item.type)
        .canCreateNew(authProvidersPerType.value)
  )
)

const canCreateProviders = computed(() => !loading.value)
const hasProviders = computed(() =>
  items.value.some((item) => item.authProviders.length > 0)
)

onMounted(async () => {
  try {
    await Promise.all([
      $store.dispatch('authProviderAdmin/fetchAll'),
      $store.dispatch('authProviderAdmin/fetchNextProviderId'),
    ])
  } finally {
    loading.value = false
  }
})

async function openCreateModal(type) {
  creating.value = type
  await nextTick()
  createModal.value?.show()
}

async function openUpdateModal(authProvider) {
  editing.value = authProvider
  await nextTick()
  updateModal.value?.show()
}

async function openDeleteModal(authProvider) {
  deleting.value = authProvider
  await nextTick()
  deleteModal.value?.show()
}
</script>
