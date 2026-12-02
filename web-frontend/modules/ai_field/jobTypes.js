import { JobType } from '@baserow/modules/core/jobTypes'

/**
 * The job that generates the values of an AI field. The new values reach the
 * clients as ordinary row updates, so a finished job needs no extra handling,
 * but a failed one tells the user what went wrong.
 */
export class GenerateAIValuesJobType extends JobType {
  static getType() {
    return 'generate_ai_values'
  }

  getIconClass() {
    return 'iconoir-sparks'
  }

  getName() {
    return 'generateAIValues'
  }

  async onJobFailed(job) {
    // An automatic update runs in the background, nobody is waiting for it.
    if (job.is_auto_update) {
      return
    }
    const { $i18n: i18n, $store: store } = this.app
    await store.dispatch('toast/error', {
      title: i18n.t('generateAIValuesJobType.failedTitle'),
      message:
        job.human_readable_error || i18n.t('generateAIValuesJobType.failed'),
    })
  }
}
