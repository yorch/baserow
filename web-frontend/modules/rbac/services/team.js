import baseService from '@baserow/modules/core/crudTable/baseService'

export default (client) =>
  Object.assign(
    baseService(
      client,
      ({ workspaceId }) => `/teams/workspace/${workspaceId}/`,
      false
    ),
    {
      get(teamId) {
        return client.get(`/teams/${teamId}/`)
      },
      fetchAll(workspaceId, { search = null, sorts = null } = {}) {
        const params = {}
        if (search) params.search = search
        if (sorts) params.sorts = sorts
        return client.get(`/teams/workspace/${workspaceId}/`, { params })
      },
      create(workspaceId, values) {
        return client.post(`/teams/workspace/${workspaceId}/`, values)
      },
      update(teamId, values) {
        return client.put(`/teams/${teamId}/`, values)
      },
      delete(teamId) {
        return client.delete(`/teams/${teamId}/`)
      },
      createSubject(teamId, values) {
        return client.post(`/teams/${teamId}/subjects/`, values)
      },
      fetchAllSubjects(teamId) {
        return client.get(`/teams/${teamId}/subjects/`)
      },
      deleteSubject(teamId, teamSubjectId) {
        return client.delete(`/teams/${teamId}/subjects/${teamSubjectId}/`)
      },
      fetchInvitations(teamId) {
        return client.get(`/teams/${teamId}/invitations/`)
      },
      createInvitation(teamId, { email, captchaToken }) {
        const body = { email }
        if (captchaToken) {
          body.captcha_token = captchaToken
        }
        return client.post(`/teams/${teamId}/invitations/`, body)
      },
      deleteInvitation(teamId, invitationId) {
        return client.delete(`/teams/${teamId}/invitations/${invitationId}/`)
      },
      fetchInvitationLinks(teamId) {
        return client.get(`/teams/${teamId}/invitation-links/`)
      },
      createInvitationLink(teamId, values = {}) {
        return client.post(`/teams/${teamId}/invitation-links/`, values)
      },
      updateInvitationLink(teamId, invitationLinkId, values) {
        return client.patch(
          `/teams/${teamId}/invitation-links/${invitationLinkId}/`,
          values
        )
      },
      deleteInvitationLink(teamId, invitationLinkId) {
        return client.delete(
          `/teams/${teamId}/invitation-links/${invitationLinkId}/`
        )
      },
    }
  )
