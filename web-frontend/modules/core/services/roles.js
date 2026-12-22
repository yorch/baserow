export default (client, $registry) => {
  return {
    // TODO implement once endpoint exists
    get(workspace) {
      return {
        data: Object.values($registry.getAll('roles')).map((role) => ({
          uid: role.getUid(),
          // The name is what the UI shows for the role, including in the identity
          // and member tables, so every role has to carry it.
          name: role.getName(),
          icon: role.getIconClass(),
          description: role.getDescription(),
          invitationSubtitle: role.getInvitationSubtitle(workspace.id),
          showIsBillable: role.showIsBillable(workspace.id),
          isBillable: role.getIsBillable(),
          isVisible: role.isVisible(workspace.id),
          isDefaultForInvitations: role.getIsDefaultForInvitations(
            workspace.id
          ),
          allowedScopeTypes: role.allowedScopeTypes,
          allowedSubjectTypes: role.allowedSubjectTypes,
        })),
      }
    },
  }
}
