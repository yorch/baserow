from urllib.parse import urljoin

from django.conf import settings
from django.urls import reverse
from django.utils.module_loading import import_string

from baserow.core.context import get_current_workspace_id

from .signing import sign_file


def build_secure_storage_class(base_storage_path: str) -> type:
    """
    :param base_storage_path: The dotted path of the storage that keeps the files.
    :return: A subclass of it, which hands out signed links of the backend instead
        of the links of the storage.
    """

    base_class = import_string(base_storage_path)

    class SecureFileStorage(base_class):
        def url(self, name, *args, **kwargs):
            signed = sign_file(name, get_current_workspace_id())
            return urljoin(
                settings.PUBLIC_BACKEND_URL,
                reverse(
                    "api:access_security_files:download", kwargs={"signed_data": signed}
                ),
            )

    SecureFileStorage.__module__ = __name__
    return SecureFileStorage


# The base class is resolved when the module is imported, which is when Django
# builds the default storage.
SecureFileStorage = build_secure_storage_class(settings.BASE_FILE_STORAGE)
