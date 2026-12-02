from rest_framework import status
from rest_framework.exceptions import APIException

ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE = "ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE"
ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED = "ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED"


class SemanticSearchNotAvailable(APIException):
    """
    Raised when semantic search is used, but the instance has no pgvector or no
    embeddings service. It's an `APIException` because the field views can't map
    the exceptions of a plugin.
    """

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE

    def __init__(self, detail=None, code=None):
        super().__init__(
            {
                "error": ERROR_SEMANTIC_SEARCH_NOT_AVAILABLE,
                "detail": detail
                or (
                    "Semantic search requires pgvector and an embeddings service to "
                    "be configured."
                ),
            },
            code=code,
        )


class SemanticSearchNotSupported(APIException):
    """Raised when semantic search is enabled for a field of an unsupported type."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_code = ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED

    def __init__(self, field_type_name: str = "", detail=None, code=None):
        super().__init__(
            {
                "error": ERROR_SEMANTIC_SEARCH_NOT_SUPPORTED,
                "detail": detail
                or (
                    f"Semantic search is not supported for fields of type "
                    f"{field_type_name}."
                ),
            },
            code=code,
        )
