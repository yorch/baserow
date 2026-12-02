export default (client) => {
  return {
    async fetchChats(workspaceId) {
      const { data } = await client.get('/assistant/chat/', {
        params: { workspace_id: workspaceId, limit: 100 },
      })
      return data
    },

    async fetchMessages(chatUuid) {
      const { data } = await client.get(`/assistant/chat/${chatUuid}/messages/`)
      return data
    },

    /** Saves the message and starts the run that answers it. */
    async sendMessage(chatUuid, { content, uiContext, tabId }) {
      const { data } = await client.post(
        `/assistant/chat/${chatUuid}/messages/`,
        { content, ui_context: uiContext, tab_id: tabId }
      )
      return data
    },

    cancel(chatUuid) {
      return client.delete(`/assistant/chat/${chatUuid}/messages/`)
    },

    submitFeedback(messageId, sentiment, feedback = null) {
      return client.put(`/assistant/messages/${messageId}/feedback/`, {
        sentiment,
        feedback,
      })
    },
  }
}
