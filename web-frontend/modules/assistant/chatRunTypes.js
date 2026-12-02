import { ChatRunType } from '@baserow/modules/core/chatRuns/chatRunType'
import { RUN_FINISHED } from '@baserow/modules/core/chatRuns/constants'

export const ASSISTANT_RUN_TYPE = 'assistant'
export const NAVIGATION_EVENT = 'navigation'
export const TITLE_EVENT = 'chat.title'

/** Keeps the assistant's chat in step with what its runs report. */
export class AssistantChatRunType extends ChatRunType {
  static getType() {
    return ASSISTANT_RUN_TYPE
  }

  refreshChat(chatId) {
    this.app.$store.dispatch('assistant/refreshChat', chatId)
  }

  shouldRetainFollower(follower) {
    return !!follower.view.message
  }

  onEvent(follower, event, live) {
    const { $store } = this.app
    switch (event.kind) {
      case TITLE_EVENT:
        $store.dispatch('assistant/updateChatTitle', {
          chatId: follower.chatId,
          title: event.data.title,
        })
        break
      case NAVIGATION_EVENT:
        // Only the tab that sent the message follows, and never a replay.
        if (live && !follower.view.cancelRequested) {
          $store.dispatch('assistant/navigate', {
            location: event.data.location,
            originTabId: event.data.origin_tab_id,
          })
        }
        break
      case RUN_FINISHED:
        $store.dispatch('assistant/runFinished', { follower })
        break
    }
  }
}
