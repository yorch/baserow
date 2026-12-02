import path from 'path'

export const routes = [
  {
    name: 'admin-audit-log',
    path: '/admin/audit-log',
    file: path.resolve(__dirname, 'pages/auditLog.vue'),
  },
  {
    name: 'workspace-audit-log',
    path: '/workspace/:workspaceId/audit-log',
    file: path.resolve(__dirname, 'pages/auditLog.vue'),
  },
]
