<template>
  <tr
    v-for="item in items"
    :key="roleAssignmentKey(item)"
    class="subject-role-assignments__row"
  >
    <td :colspan="columns.length" class="subject-role-assignments__cell">
      <div class="subject-role-assignments__item">
        <div class="subject-role-assignments__name">
          <i :class="iconOf(item)" aria-hidden="true"></i>
          <span>{{ item.name }}</span>
          <span
            v-if="getRoleAssignmentPath(item)"
            class="subject-role-assignments__path"
          >
            {{ getRoleAssignmentPath(item) }}
          </span>
        </div>
        <div class="subject-role-assignments__role">
          <ScopeRoleSelector
            :value="roleOf(item)"
            :roles="rolesFor(item)"
            :disabled="isReadOnly(item)"
            :allow-removing-role="false"
            :workspace="workspace"
            @input="({ uid }) => updateRole(item, uid)"
          />
          <ButtonIcon
            v-if="!isReadOnly(item)"
            icon="iconoir-bin"
            :title="$t('subjectRoleAssignments.remove', { name: item.name })"
            @click="remove(item)"
          />
        </div>
      </div>
    </td>
  </tr>
  <tr v-if="remaining > 0" class="subject-role-assignments__row">
    <td :colspan="columns.length" class="subject-role-assignments__cell">
      <a
        class="subject-role-assignments__more"
        :class="{ 'subject-role-assignments__more--loading': loading }"
        @click.prevent="loadMore"
      >
        {{ $t('subjectRoleAssignments.showMore', { count: nextPageSize }) }}
      </a>
    </td>
  </tr>
</template>

<script setup>
import { computed, onMounted, ref } from 'vue'
import { useNuxtApp } from '#imports'
import ScopeRoleSelector from '@baserow/modules/core/components/invitation/ScopeRoleSelector'
import { notifyIf } from '@baserow/modules/core/utils/error'
import RoleAssignmentService from '@baserow/modules/rbac/services/roleAssignments'
import { filterRoles } from '@baserow/modules/rbac/utils/roles'
import {
  SUBJECT_ROLE_ASSIGNMENTS_PAGE_SIZE,
  appendRoleAssignments,
  getNextPageSize,
  getRemainingCount,
  getRoleAssignmentPath,
  roleAssignmentKey,
} from '@baserow/modules/rbac/utils/subjectRoleAssignments'

const props = defineProps({
  workspace: { type: Object, required: true },
  columns: { type: Array, required: true },
  subjectType: { type: String, required: true },
  subjectId: { type: Number, required: true },
})

const { $client, $store, $hasPermission } = useNuxtApp()

const items = ref([])
const count = ref(0)
const loading = ref(false)

const remaining = computed(() => getRemainingCount(count.value, items.value))
const nextPageSize = computed(() => getNextPageSize(remaining.value))

const ownUserId = computed(() => $store.getters['auth/getUserId'])

const SCOPE_ICONS = {
  application: 'iconoir-database',
  database_table: 'iconoir-table',
  database_view: 'iconoir-eye-empty',
}

function iconOf(item) {
  return SCOPE_ICONS[item.scope_type] || 'iconoir-shield'
}

function roleOf(item) {
  return (
    props.workspace._.roles.find((role) => role.uid === item.role) || {
      uid: item.role,
      name: item.role,
    }
  )
}

function rolesFor(item) {
  return filterRoles(props.workspace._.roles, {
    scopeType: item.scope_type,
    subjectType: props.subjectType,
  })
}

// The own roles can't be changed, and a role that is locked by a role that is
// given on a parent can't be changed from here.
function isReadOnly(item) {
  return (
    (props.subjectType === 'auth.User' &&
      props.subjectId === ownUserId.value) ||
    item.locked_by !== null ||
    !$hasPermission(
      'workspace.assign_role',
      props.workspace,
      props.workspace.id
    )
  )
}

async function load(limit) {
  loading.value = true
  try {
    const { data } = await RoleAssignmentService(
      $client
    ).getSubjectRoleAssignments(
      props.workspace.id,
      props.subjectType,
      props.subjectId,
      { offset: items.value.length, limit }
    )
    count.value = data.count
    items.value = appendRoleAssignments(items.value, data.results)
  } catch (error) {
    notifyIf(error, 'workspace')
  } finally {
    loading.value = false
  }
}

function loadMore() {
  if (!loading.value) {
    return load(SUBJECT_ROLE_ASSIGNMENTS_PAGE_SIZE)
  }
}

async function assign(item, roleUid) {
  await RoleAssignmentService($client).assignRole(
    props.subjectId,
    props.subjectType,
    props.workspace.id,
    item.scope_id,
    item.scope_type,
    roleUid
  )
}

async function updateRole(item, roleUid) {
  const previous = item.role
  item.role = roleUid
  try {
    await assign(item, roleUid)
  } catch (error) {
    item.role = previous
    notifyIf(error, 'workspace')
  }
}

async function remove(item) {
  try {
    await assign(item, null)
    items.value = items.value.filter((other) => other !== item)
    count.value -= 1
  } catch (error) {
    notifyIf(error, 'workspace')
  }
}

onMounted(() => load(SUBJECT_ROLE_ASSIGNMENTS_PAGE_SIZE))
</script>
