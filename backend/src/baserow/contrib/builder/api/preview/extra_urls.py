# Extension point: dotted paths of lists of url patterns that other apps want mounted
# below `/api/builder/preview/`. The preview cookie is only sent to that path, so
# preview routes have to live there. Apps append to it in their `AppConfig.ready`.
EXTRA_PREVIEW_URLPATTERNS: list[str] = []
