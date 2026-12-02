import dataclasses
import posixpath
from typing import BinaryIO

from django.conf import settings
from django.core.signing import BadSignature, SignatureExpired

from baserow.core.exceptions import WorkspaceDoesNotExist
from baserow.core.handler import CoreHandler
from baserow.core.operations import ReadWorkspaceOperationType
from baserow.core.storage import get_default_storage

from .constants import PERMISSION_DISABLED, PERMISSION_WORKSPACE_ACCESS
from .exceptions import SecureFileServeException
from .signing import unsign_file


@dataclasses.dataclass
class SecureFile:
    name: str
    path: str

    def open(self) -> BinaryIO:
        return get_default_storage().open(self.path, "rb")


class SecureFileServeHandler:
    @classmethod
    def extract_file_info_or_raise(cls, user, signed_data: str) -> SecureFile:
        """
        Checks that the link is valid and that the user may open it.

        :raises SecureFileServeException: When the link is invalid, expired or not
            for this user, or when the file is gone.
        """

        try:
            payload = unsign_file(signed_data)
        except SignatureExpired:
            raise SecureFileServeException("File expired")
        except BadSignature:
            raise SecureFileServeException("Invalid signature")

        cls._check_permission(user, payload["workspace_id"])

        path = payload["name"]
        if not get_default_storage().exists(path):
            raise SecureFileServeException("File does not exist")
        return SecureFile(name=posixpath.basename(path), path=path)

    @classmethod
    def _check_permission(cls, user, workspace_id) -> None:
        permission = settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION
        if permission == PERMISSION_DISABLED:
            return
        if not user or not user.is_authenticated:
            raise SecureFileServeException("User is not authenticated")
        if user.is_staff and workspace_id is None:
            return
        if permission != PERMISSION_WORKSPACE_ACCESS:
            return
        if workspace_id is None:
            raise SecureFileServeException("Workspace id is required")
        try:
            workspace = CoreHandler().get_workspace(workspace_id)
        except WorkspaceDoesNotExist:
            raise SecureFileServeException("Workspace does not exist")
        allowed = CoreHandler().check_permissions(
            user,
            ReadWorkspaceOperationType.type,
            workspace=workspace,
            context=workspace,
            raise_permission_exceptions=False,
        )
        if not allowed:
            raise SecureFileServeException("Can't access file")
