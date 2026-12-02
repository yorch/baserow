from django.urls import re_path

from .timeline import PublicTimelineViewRowsView, TimelineViewView

app_name = "baserow.contrib.extra_views.api.timeline"

urlpatterns = [
    re_path(r"(?P<view_id>[0-9]+)/$", TimelineViewView.as_view(), name="list"),
    re_path(
        r"(?P<slug>[-\w]+)/public/rows/$",
        PublicTimelineViewRowsView.as_view(),
        name="public_rows",
    ),
]
