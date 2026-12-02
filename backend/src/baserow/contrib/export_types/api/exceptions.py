class PublicViewExportNotAllowed(Exception):
    """
    Raised when the owner of a shared view didn't enable exporting on it.
    """
