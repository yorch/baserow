from typing import Optional

from django.conf import settings
from django.core.signing import BadSignature, TimestampSigner

from .constants import SECURE_FILE_SALT


def sign_file(name: str, workspace_id: Optional[int]) -> str:
    """
    :param name: The name of the file in the storage.
    :param workspace_id: The workspace the link is made in, if any.
    :return: The signed payload of the link.
    """

    return TimestampSigner(salt=SECURE_FILE_SALT).sign_object(
        {"name": name, "workspace_id": workspace_id}
    )


def unsign_file(signed_data: str) -> dict:
    """
    :raises django.core.signing.SignatureExpired: When the link is too old.
    :raises django.core.signing.BadSignature: When the payload was changed or isn't
        what `sign_file` makes.
    :return: A dict with the `name` and the `workspace_id`.
    """

    payload = TimestampSigner(salt=SECURE_FILE_SALT).unsign_object(
        signed_data,
        max_age=getattr(
            settings, "BASEROW_SERVE_FILES_THROUGH_BACKEND_EXPIRE_SECONDS", None
        ),
    )
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("name"), str)
        or not isinstance(payload.get("workspace_id"), (int, type(None)))
    ):
        raise BadSignature("Malformed payload")
    return payload
