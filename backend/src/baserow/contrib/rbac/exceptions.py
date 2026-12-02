class RoleNotExist(Exception):
    """Raised when the requested role doesn't exist or can't be used."""


class ScopeNotExist(Exception):
    """Raised when the scope doesn't exist, can't get roles or isn't in the workspace."""


class SubjectNotExist(Exception):
    """Raised when the subject doesn't exist or isn't in the workspace."""


class SubjectUnsupported(Exception):
    """Raised when the type of the subject can't be given the role or added."""


class RoleUnsupported(Exception):
    """Raised when the role can't be given on the scope."""


class ScopedInvitationDoesNotExist(Exception):
    """Raised when the scoped invitation doesn't exist."""


class CannotAssignRoleToSelf(Exception):
    """Raised when someone tries to change their own role."""


class DuplicateRoleAssignments(Exception):
    """Raised when a batch gives a subject two roles on one scope."""

    def __init__(self, duplicates=None, *args, **kwargs):
        self.duplicates = duplicates or []
        super().__init__(*args, **kwargs)


class TeamDoesNotExist(Exception):
    """Raised when the team doesn't exist."""


class TeamNameNotUnique(Exception):
    """Raised when the workspace has a team with the same name."""


class TeamSubjectDoesNotExist(Exception):
    """Raised when the team membership doesn't exist."""


class TeamSubjectBulkDoesNotExist(Exception):
    """Raised when some of the subjects to add to a team don't exist."""


class SubjectBadRequest(Exception):
    """Raised when neither the id nor the email of a subject is given."""


class SubjectNotInWorkspace(Exception):
    """Raised when the subject of a team doesn't belong to the workspace."""


class TeamInvitationDoesNotExist(Exception):
    """Raised when the invitation of a team doesn't exist."""


class CannotAssignRoleExceptionToAdmin(Exception):
    """Raised when an exception is assigned to a scope the subject administrates."""
