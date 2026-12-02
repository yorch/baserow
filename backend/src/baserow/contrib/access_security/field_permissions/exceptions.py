class SubjectNotExist(Exception):
    """
    Raised when a selected subject doesn't exist or isn't part of the workspace. The
    two cases are the same on purpose, so ids of other workspaces can't be probed.
    """


class SubjectUnsupported(Exception):
    """Raised when a subject type can't be selected for a field."""
