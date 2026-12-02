from rest_framework.status import HTTP_403_FORBIDDEN

ERROR_PUBLIC_VIEW_EXPORT_NOT_ALLOWED = (
    "ERROR_PUBLIC_VIEW_EXPORT_NOT_ALLOWED",
    HTTP_403_FORBIDDEN,
    "Exporting is not allowed on this publicly shared view.",
)
