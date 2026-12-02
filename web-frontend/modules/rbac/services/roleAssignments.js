const scopeParams = (scopeId, scopeType) => ({
  scope_id: scopeId,
  scope_type: scopeType,
})

export default (client) => ({
  /**
   * Gives the subject the role on the scope, or takes the role away when `roleUid`
   * is null.
   */
  assignRole(subjectId, subjectType, workspaceId, scopeId, scopeType, roleUid) {
    return client.post(`/role/${workspaceId}/`, {
      subject_id: subjectId,
      subject_type: subjectType,
      role: roleUid,
      ...scopeParams(scopeId, scopeType),
    })
  },
  /**
   * Assigns many roles at once, `items` have the same shape as the body of
   * `assignRole`.
   */
  assignRoleBatch(workspaceId, items) {
    return client.post(`/role/${workspaceId}/batch/`, { items })
  },
  getRoleAssignments(workspaceId, scopeId, scopeType) {
    return client.get(`/role/${workspaceId}/`, {
      params: scopeParams(scopeId, scopeType),
    })
  },
  getSubjectRoleAssignments(
    workspaceId,
    subjectType,
    subjectId,
    { offset = 0, limit = 10 } = {}
  ) {
    return client.get(`/role/${workspaceId}/subject-role-assignments/`, {
      params: {
        subject_type: subjectType,
        subject_id: subjectId,
        offset,
        limit,
      },
    })
  },
  getEffectiveAccess(workspaceId, scopeId, scopeType) {
    return client.get(`/role/${workspaceId}/effective-access/`, {
      params: scopeParams(scopeId, scopeType),
    })
  },
  createScopedInvitation(
    workspaceId,
    { email, roleUid, scopeId, scopeType, captchaToken }
  ) {
    const body = { email, role: roleUid, ...scopeParams(scopeId, scopeType) }
    if (captchaToken) {
      body.captcha_token = captchaToken
    }
    return client.post(`/role/${workspaceId}/invitations/`, body)
  },
  getScopedInvitations(workspaceId, scopeId, scopeType) {
    return client.get(`/role/${workspaceId}/invitations/`, {
      params: scopeParams(scopeId, scopeType),
    })
  },
  updateScopedInvitation(invitationId, roleUid) {
    return client.patch(`/role/invitations/${invitationId}/`, {
      role: roleUid,
    })
  },
  deleteScopedInvitation(invitationId) {
    return client.delete(`/role/invitations/${invitationId}/`)
  },
  getScopedInvitationLinks(workspaceId, scopeId, scopeType) {
    return client.get(`/role/${workspaceId}/invitation-links/`, {
      params: scopeParams(scopeId, scopeType),
    })
  },
  createScopedInvitationLink(
    workspaceId,
    { permissions, scopeId, scopeType, name }
  ) {
    const body = { permissions, ...scopeParams(scopeId, scopeType) }
    if (name !== undefined) {
      body.name = name
    }
    return client.post(`/role/${workspaceId}/invitation-links/`, body)
  },
  updateScopedInvitationLink(invitationLinkId, values) {
    return client.patch(`/role/invitation-links/${invitationLinkId}/`, values)
  },
  deleteScopedInvitationLink(invitationLinkId) {
    return client.delete(`/role/invitation-links/${invitationLinkId}/`)
  },
})
