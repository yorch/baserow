import path from 'path'

const publicViewPage = path.resolve(
  __dirname,
  '../database/pages/publicView.vue'
)

export const routes = [
  {
    name: 'database-public-kanban-view',
    path: '/public/kanban/:slug',
    file: publicViewPage,
  },
  {
    name: 'database-public-calendar-view',
    path: '/public/calendar/:slug',
    file: publicViewPage,
  },
  {
    name: 'database-public-timeline-view',
    path: '/public/timeline/:slug',
    file: publicViewPage,
  },
]
