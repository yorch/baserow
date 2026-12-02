import { computed, ref } from 'vue'
import { useStore } from 'vuex'
import { useNuxtApp } from '#app'

import { notifyIf } from '@baserow/modules/core/utils/error'
import AIFieldService from '@baserow/modules/ai_field/services/aiField'

const ENDED_STATES = ['finished', 'failed', 'cancelled']

/**
 * Starts the generation of the values of an AI field and tells whether it is
 * still running. The values themselves arrive as row updates.
 *
 * @param {Function} getField Returns the AI field to generate the values of.
 */
export function useGenerateAIValues(getField) {
  const store = useStore()
  const { $client } = useNuxtApp()

  const starting = ref(false)
  const jobId = ref(null)

  const job = computed(() =>
    jobId.value === null ? null : store.getters['job/get'](jobId.value)
  )
  const running = computed(
    () =>
      starting.value ||
      (job.value !== null && job.value !== undefined
        ? !ENDED_STATES.includes(job.value.state)
        : false)
  )

  async function start(request) {
    if (running.value) {
      return null
    }
    starting.value = true
    try {
      const { data } = await request(AIFieldService($client), getField())
      const created = await store.dispatch('job/create', data)
      jobId.value = created.id
      return created
    } catch (error) {
      notifyIf(error, 'field')
      return null
    } finally {
      starting.value = false
    }
  }

  /** Generates the values of specific rows. */
  function generateForRows(rowIds) {
    return start((service, field) => service.generateValues(field.id, rowIds))
  }

  /** Generates the values of the rows of a view, or of the whole table. */
  function generateForView(options) {
    return start((service, field) =>
      service.generateValuesForView(field.id, options)
    )
  }

  return { running, job, generateForRows, generateForView }
}
