SECURE_FILE_SALT = "secure_file_serve"
SECURE_STORAGE_PATH = (
    "baserow.contrib.access_security.secure_files.storage.SecureFileStorage"
)

# Who may open a signed link.
PERMISSION_DISABLED = "DISABLED"
PERMISSION_SIGNED_IN = "SIGNED_IN"
PERMISSION_WORKSPACE_ACCESS = "WORKSPACE_ACCESS"
PERMISSION_VALUES = (
    PERMISSION_DISABLED,
    PERMISSION_SIGNED_IN,
    PERMISSION_WORKSPACE_ACCESS,
)

# The types a browser can show next to the page without risk. Everything else is
# offered as a download.
INLINE_CONTENT_TYPES = {
    "application/pdf",
    "image/avif",
    "image/gif",
    "image/jpeg",
    "image/png",
    "image/tiff",
    "image/vnd.microsoft.icon",
    "image/webp",
    "text/plain",
}
CONTENT_SECURITY_POLICY = (
    "sandbox; default-src 'none'; script-src 'none'; object-src 'none'; base-uri 'none'"
)
