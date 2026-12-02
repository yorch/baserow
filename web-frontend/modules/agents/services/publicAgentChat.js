import { createStreamAdapter } from '@baserow/modules/core/chatRuns/stream'

const HEADER = 'Baserow-Agent-Chat-Authorization'

const config = (token) =>
  token ? { headers: { [HEADER]: `JWT ${token}` } } : {}

export default (client) => {
  const base = (slug) => `/agent/public-chat/${encodeURIComponent(slug)}`
  return {
    getInfo(slug, token) {
      return client.get(`${base(slug)}/`, config(token))
    },
    authorize(slug, password) {
      return client.post(`${base(slug)}/auth/`, { password })
    },
    start(slug, token, key, content) {
      return client.post(
        `${base(slug)}/conversations/`,
        { key, content },
        config(token)
      )
    },
    getConversation(slug, token) {
      return client.get(`${base(slug)}/conversation/`, config(token))
    },
    send(slug, token, uuid, content) {
      return client.post(
        `${base(slug)}/conversation/messages/`,
        { uuid, content },
        config(token)
      )
    },
    stop(slug, token) {
      return client.post(`${base(slug)}/conversation/stop/`, {}, config(token))
    },
    /** Reads the records of a reply after `cursor` until the run ends. */
    stream(slug, token, runId, cursor, onRecord, signal) {
      return client.get(
        `/chat-runs/agent-public-chat/${encodeURIComponent(slug)}/stream/`,
        {
          ...config(token),
          params: { run_id: runId, cursor },
          adapter: createStreamAdapter(onRecord, signal),
        }
      )
    },
  }
}
