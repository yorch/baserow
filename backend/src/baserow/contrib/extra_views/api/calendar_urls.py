from django.urls import re_path

from .calendar import (
    CalendarViewICalFeedView,
    CalendarViewView,
    PublicCalendarViewView,
    RotateCalendarIcalSlugView,
)

app_name = "baserow.contrib.extra_views.api.calendar"

urlpatterns = [
    re_path(r"(?P<view_id>[0-9]+)/$", CalendarViewView.as_view(), name="list"),
    re_path(
        r"(?P<view_id>[0-9]+)/ical_slug_rotate/$",
        RotateCalendarIcalSlugView.as_view(),
        name="rotate_ical_slug",
    ),
    re_path(
        r"(?P<slug>[-\w]+)/public/rows/$",
        PublicCalendarViewView.as_view(),
        name="public_rows",
    ),
    re_path(
        r"(?P<ical_slug>[-\w]+)\.ics$",
        CalendarViewICalFeedView.as_view(),
        name="ical_feed",
    ),
]
