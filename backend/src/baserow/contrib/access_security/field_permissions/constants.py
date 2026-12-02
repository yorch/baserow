ROLE_EDITOR = "EDITOR"
ROLE_BUILDER = "BUILDER"
ROLE_ADMIN = "ADMIN"
ROLE_CUSTOM = "CUSTOM"
ROLE_NOBODY = "NOBODY"

# The editor role is the default and is never stored.
STORED_ROLES = (ROLE_BUILDER, ROLE_ADMIN, ROLE_CUSTOM, ROLE_NOBODY)
ROLE_CHOICES = [(role, role) for role in STORED_ROLES]
ALL_ROLES = (ROLE_EDITOR, *STORED_ROLES)

# Which role levels may write a field restricted to a role.
ALLOWED_ROLES_MAP = {
    ROLE_ADMIN: {ROLE_ADMIN},
    ROLE_BUILDER: {ROLE_BUILDER, ROLE_ADMIN},
    ROLE_EDITOR: {ROLE_EDITOR, ROLE_BUILDER, ROLE_ADMIN},
}

# The subject types that the custom role can select.
SUBJECT_TYPES = {"auth.User"}
