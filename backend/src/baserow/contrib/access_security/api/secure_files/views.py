import mimetypes

from django.conf import settings
from django.http import FileResponse

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.request import Request
from rest_framework.views import APIView

from baserow.api.decorators import map_exceptions
from baserow.api.schemas import get_error_schema
from baserow.contrib.access_security.secure_files.authentication import (
    AuthenticateFromUserSessionAuthentication,
)
from baserow.contrib.access_security.secure_files.constants import (
    CONTENT_SECURITY_POLICY,
    INLINE_CONTENT_TYPES,
    PERMISSION_DISABLED,
)
from baserow.contrib.access_security.secure_files.exceptions import (
    SecureFileServeException,
)
from baserow.contrib.access_security.secure_files.handler import (
    SecureFileServeHandler,
)

from .errors import ERROR_SECURE_FILE_SERVE_EXCEPTION


class BinaryRenderer(BaseRenderer):
    media_type = "application/octet-stream"
    format = "binary"
    charset = None
    render_style = "binary"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        if isinstance(data, (dict, list)):
            # An error, the file itself is streamed without a renderer.
            response = (renderer_context or {}).get("response")
            if response is not None:
                response["Content-Type"] = "application/json"
            return JSONRenderer().render(data, accepted_media_type, renderer_context)
        return data


def is_safe_to_show_inline(file_name: str) -> bool:
    content_type, encoding = mimetypes.guess_type(file_name)
    return encoding is None and content_type in INLINE_CONTENT_TYPES


class SecureFileServeDownloadView(APIView):
    permission_classes = []
    renderer_classes = [BinaryRenderer]

    def get_authenticators(self):
        # Read per request, so the setting can change without reloading the urls.
        if (
            settings.BASEROW_SERVE_FILES_THROUGH_BACKEND_PERMISSION
            == PERMISSION_DISABLED
        ):
            return []
        return [AuthenticateFromUserSessionAuthentication()]

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="signed_data",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.STR,
                description="The signed link of the file.",
            ),
            OpenApiParameter(
                name="dl",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                description="Download the file under this name.",
            ),
        ],
        tags=["Secure file serve"],
        operation_id="secure_file_serve_download",
        description="Serves a file through a signed link. Depending on the "
        "configuration the link also requires a signed in user or access to the "
        "workspace of the file.",
        auth=[],
        responses={
            200: OpenApiTypes.BINARY,
            403: get_error_schema(["ERROR_SECURE_FILE_SERVE_EXCEPTION"]),
        },
    )
    @map_exceptions({SecureFileServeException: ERROR_SECURE_FILE_SERVE_EXCEPTION})
    def get(self, request: Request, signed_data: str) -> FileResponse:
        secure_file = SecureFileServeHandler.extract_file_info_or_raise(
            request.user, signed_data
        )
        download_name = request.GET.get("dl")
        response = FileResponse(
            secure_file.open(),
            as_attachment=bool(download_name)
            or not is_safe_to_show_inline(secure_file.name),
            filename=download_name or secure_file.name,
        )
        response["Content-Security-Policy"] = CONTENT_SECURITY_POLICY
        return response
