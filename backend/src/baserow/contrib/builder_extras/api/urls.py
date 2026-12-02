from django.urls import re_path

from baserow.contrib.builder.api.domains.public_views import (
    BUILDER_PUBLIC_RENDER_AUTHENTICATION_CLASSES,
)
from baserow.contrib.builder.preview.authentication import BuilderPreviewAuthentication

from .views import (
    CustomCSSView,
    CustomHTMLView,
    CustomJSView,
    PreviewCSSView,
    PreviewHTMLView,
    PreviewJSView,
)

app_name = "baserow.contrib.builder_extras.api"

urlpatterns = [
    re_path(
        r"builder/(?P<builder_id>[0-9]+)/css/public/$",
        CustomCSSView.as_view(
            authentication_classes=BUILDER_PUBLIC_RENDER_AUTHENTICATION_CLASSES
        ),
        name="public_css",
    ),
    re_path(
        r"builder/(?P<builder_id>[0-9]+)/js/public/$",
        CustomJSView.as_view(
            authentication_classes=BUILDER_PUBLIC_RENDER_AUTHENTICATION_CLASSES
        ),
        name="public_js",
    ),
    re_path(
        r"builder/(?P<builder_id>[0-9]+)/html/public/$",
        CustomHTMLView.as_view(
            authentication_classes=BUILDER_PUBLIC_RENDER_AUTHENTICATION_CLASSES
        ),
        name="public_html",
    ),
]

# Mounted in the preview urls of the builder, because the preview cookie is only sent
# to the paths below `/api/builder/preview/<builder_id>/`.
preview_urlpatterns = [
    re_path(
        r"(?P<builder_id>[0-9]+)/custom-code/css/$",
        PreviewCSSView.as_view(
            authentication_classes=(BuilderPreviewAuthentication,), schema=None
        ),
        name="custom_code_css",
    ),
    re_path(
        r"(?P<builder_id>[0-9]+)/custom-code/js/$",
        PreviewJSView.as_view(
            authentication_classes=(BuilderPreviewAuthentication,), schema=None
        ),
        name="custom_code_js",
    ),
    re_path(
        r"(?P<builder_id>[0-9]+)/custom-code/html/$",
        PreviewHTMLView.as_view(
            authentication_classes=(BuilderPreviewAuthentication,), schema=None
        ),
        name="custom_code_html",
    ),
]
