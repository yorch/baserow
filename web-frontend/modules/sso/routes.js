import path from 'path'

export const routes = [
  {
    name: 'admin-auth-providers',
    path: '/admin/auth-providers',
    file: path.resolve(__dirname, 'pages/admin/authProviders.vue'),
  },
  {
    name: 'login-saml',
    path: '/login/saml',
    file: path.resolve(__dirname, 'pages/loginWithSAML.vue'),
  },
  {
    name: 'login-error',
    path: '/login/error',
    file: path.resolve(__dirname, 'pages/loginError.vue'),
  },
]
