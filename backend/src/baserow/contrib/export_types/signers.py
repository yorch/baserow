from django.conf import settings

from itsdangerous import BadData, URLSafeTimedSerializer

SALT = "export-public-view"


def _get_signer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.SECRET_KEY, SALT)


def export_job_id_to_token(job_id: int) -> str:
    """
    Signs the export job id so the anonymous creator of a public export is the only
    one that can poll it, instead of everyone enumerating sequential job ids.
    """

    return _get_signer().dumps(job_id)


def token_to_export_job_id(token: str) -> int:
    """
    :raises itsdangerous.BadData: When the token is tampered with, malformed or
        older than the lifetime of the export file.
    """

    job_id = _get_signer().loads(
        token, max_age=settings.EXPORT_FILE_EXPIRE_MINUTES * 60
    )
    if not isinstance(job_id, int) or isinstance(job_id, bool):
        raise BadData("Invalid job id.")
    return job_id
