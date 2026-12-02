from django.http import Http404, HttpResponse, JsonResponse

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from baserow.api.applications.errors import ERROR_APPLICATION_DOES_NOT_EXIST
from baserow.api.decorators import map_exceptions
from baserow.api.schemas import get_error_schema
from baserow.contrib.builder.errors import ERROR_BUILDER_DOES_NOT_EXIST
from baserow.contrib.builder.exceptions import BuilderDoesNotExist
from baserow.contrib.builder.service import BuilderService
from baserow.core.exceptions import ApplicationDoesNotExist

BUILDER_ID_PARAMETER = OpenApiParameter(
    name="builder_id",
    location=OpenApiParameter.PATH,
    type=OpenApiTypes.INT,
    description="The id of the builder application.",
)

ERRORS = {
    BuilderDoesNotExist: ERROR_BUILDER_DOES_NOT_EXIST,
    ApplicationDoesNotExist: ERROR_APPLICATION_DOES_NOT_EXIST,
}


class BaseCustomCodeView(APIView):
    """
    Serves a piece of the custom code of a builder. The code of a builder whose
    content isn't trusted yet is never served.
    """

    permission_classes = (AllowAny,)
    # True serves the published copy of an application, False its previewed draft.
    published = True

    def get_builder(self, request, builder_id):
        builder = BuilderService().get_builder(request.user, builder_id)
        if builder.untrusted_content or builder.is_published != self.published:
            raise Http404("Not found")
        return builder

    def render(self, builder):
        raise NotImplementedError

    @map_exceptions(ERRORS)
    def get(self, request, builder_id):
        return self.render(self.get_builder(request, builder_id))


class CustomCSSView(BaseCustomCodeView):
    @extend_schema(
        parameters=[BUILDER_ID_PARAMETER],
        tags=["Builder custom code"],
        operation_id="get_builder_custom_css",
        description="Returns the custom CSS of the builder.",
        responses={
            200: OpenApiTypes.STR,
            404: get_error_schema(["ERROR_APPLICATION_DOES_NOT_EXIST"]),
        },
    )
    def get(self, request, builder_id):
        return super().get(request, builder_id)

    def render(self, builder):
        return HttpResponse(
            builder.custom_code.css, content_type="text/css; charset=utf-8"
        )


class CustomJSView(BaseCustomCodeView):
    @extend_schema(
        parameters=[BUILDER_ID_PARAMETER],
        tags=["Builder custom code"],
        operation_id="get_builder_custom_js",
        description="Returns the custom JavaScript of the builder.",
        responses={
            200: OpenApiTypes.STR,
            404: get_error_schema(["ERROR_APPLICATION_DOES_NOT_EXIST"]),
        },
    )
    def get(self, request, builder_id):
        return super().get(request, builder_id)

    def render(self, builder):
        return HttpResponse(
            builder.custom_code.js, content_type="application/javascript"
        )


class CustomHTMLView(BaseCustomCodeView):
    @extend_schema(
        parameters=[BUILDER_ID_PARAMETER],
        tags=["Builder custom code"],
        operation_id="get_builder_custom_html",
        description="Returns the custom head HTML of the builder.",
        responses={
            200: OpenApiTypes.OBJECT,
            404: get_error_schema(["ERROR_APPLICATION_DOES_NOT_EXIST"]),
        },
    )
    def get(self, request, builder_id):
        return super().get(request, builder_id)

    def render(self, builder):
        response = JsonResponse({"html": builder.custom_code.html})
        response["Cache-Control"] = "no-store"
        return response


class PreviewCSSView(CustomCSSView):
    published = False


class PreviewJSView(CustomJSView):
    published = False


class PreviewHTMLView(CustomHTMLView):
    published = False
