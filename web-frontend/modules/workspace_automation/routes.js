import path from 'path'

export const routes = [
  {
    name: 'admin-data-scanner',
    path: '/admin/data-scanner',
    redirect: { name: 'admin-data-scanner-scans' },
    file: path.resolve(__dirname, 'pages/scans.vue'),
  },
  {
    name: 'admin-data-scanner-scans',
    path: '/admin/data-scanner/scans',
    file: path.resolve(__dirname, 'pages/scans.vue'),
  },
  {
    name: 'admin-data-scanner-results',
    path: '/admin/data-scanner/results',
    file: path.resolve(__dirname, 'pages/results.vue'),
  },
]
