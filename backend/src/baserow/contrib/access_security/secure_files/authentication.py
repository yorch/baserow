import time
from typing import Optional, Tuple
from urllib.parse import unquote

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.signing import BadSignature, TimestampSigner, b62_decode

from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed

from baserow.core.user.handler import UserHandler
from baserow.core.user.utils import USER_SESSION_SALT

MISSING_OR_INVALID = "Missing or invalid user session."


def get_user_session_cookie_name() -> str:
    return f"{settings.FRONTEND_COOKIE_PREFIX}user_session"


def _unsign_session(value: str) -> Tuple[dict, int]:
    """
    :raises BadSignature: When the cookie isn't a valid, unexpired session.
    :return: The payload and the time it was signed at.
    """

    max_age = settings.REFRESH_TOKEN_LIFETIME.total_seconds()
    payload = None
    # Sessions that don't carry a session hash are signed without the salt.
    for salt in (USER_SESSION_SALT, "django.core.signing.TimestampSigner"):
        try:
            payload = TimestampSigner(salt=salt).unsign_object(value, max_age=max_age)
            break
        except BadSignature:
            continue
    if not isinstance(payload, dict):
        raise BadSignature("Invalid session")
    signed_at = b62_decode(value.rsplit(":", 2)[1])
    return payload, signed_at


class AuthenticateFromUserSessionAuthentication(BaseAuthentication):
    """
    A browser opening a link can't send the Authorization header, so the user is read
    from the signed session cookie the frontend sets when logging in. It's only
    meant for reading files: a cookie is sent with every request, which makes it
    unsafe for anything that changes data.
    """

    def authenticate(self, request) -> Optional[Tuple]:
        cookie = request.COOKIES.get(get_user_session_cookie_name())
        if not cookie:
            raise AuthenticationFailed(MISSING_OR_INVALID)
        try:
            payload, signed_at = _unsign_session(unquote(cookie))
            user_id = int(payload["user_id"])
        except (BadSignature, KeyError, TypeError, ValueError):
            raise AuthenticationFailed(MISSING_OR_INVALID)

        user = (
            get_user_model()
            .objects.select_related("profile")
            .filter(id=user_id, is_active=True)
            .first()
        )
        if user is None:
            raise AuthenticationFailed(MISSING_OR_INVALID)

        handler = UserHandler()
        hashes = [payload.get("session_hash") or payload.get("token_hash")]
        if any(h and handler.refresh_token_hash_is_blacklisted(h) for h in hashes):
            raise AuthenticationFailed(MISSING_OR_INVALID)
        expires_at = payload.get("expires_at")
        if expires_at is not None and expires_at < time.time():
            raise AuthenticationFailed(MISSING_OR_INVALID)
        if user.profile.iat_before_last_password_change(signed_at):
            raise AuthenticationFailed(MISSING_OR_INVALID)
        return user, None

    def authenticate_header(self, request):
        return "Session"
