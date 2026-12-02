export const CAPABILITIES = Object.freeze(['chat', 'approve', 'continue'])

export const ROLE = Object.freeze({
  EDITOR: 'EDITOR',
  ADMIN: 'ADMIN',
  CUSTOM: 'CUSTOM',
  NOBODY: 'NOBODY',
})

export const API_ERROR_CODE = Object.freeze({
  UNAUTHORIZED: 'ERROR_AGENT_PUBLIC_CHAT_UNAUTHORIZED',
  WRONG_PASSWORD: 'ERROR_AGENT_PUBLIC_CHAT_WRONG_PASSWORD',
  NOT_FOUND: 'ERROR_AGENT_CHANNEL_DOES_NOT_EXIST',
  RULE_LEAVES_NO_APPROVER: 'ERROR_AGENT_RULE_LEAVES_NO_APPROVER',
  RUN_IN_PROGRESS: 'ERROR_CHAT_RUN_IN_PROGRESS',
  BUSY: 'ERROR_AGENT_BUSY',
  NOT_READY: 'ERROR_AGENT_NOT_READY',
})

export const PASSWORD_MIN_LENGTH = 8
export const STORAGE_PREFIX = 'baserow-agent-public-chat:'
export const CLOSE_MESSAGE_TYPE = 'baserow-agent-chat:close'
export const BACKGROUNDS = Object.freeze(['gradient', 'plain'])
export const BUTTON_POSITIONS = Object.freeze(['bottom_right', 'bottom_left'])
export const DEFAULT_ACCENT_COLOR = '#5190ef'
