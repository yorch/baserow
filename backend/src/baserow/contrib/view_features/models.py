"""
The `view_features` app doesn't define any database models: everything it persists
lives in the core view tables (`View.ownership_type`, `View.owned_by`,
`FormView.mode` and `ViewDecoration`). The constants below are the identifiers that
this app adds to those columns.
"""

OWNERSHIP_TYPE_PERSONAL = "personal"
"""The ownership type of a view that only its owner can see and use."""
