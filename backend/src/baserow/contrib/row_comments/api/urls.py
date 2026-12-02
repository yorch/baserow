from django.urls import re_path

from .views import RowCommentsNotificationModeView, RowCommentsView, RowCommentView

app_name = "baserow.contrib.row_comments.api"

urlpatterns = [
    re_path(
        r"(?P<table_id>[0-9]+)/comment/(?P<comment_id>[0-9]+)/$",
        RowCommentView.as_view(),
        name="comment",
    ),
    re_path(
        r"(?P<table_id>[0-9]+)/(?P<row_id>[0-9]+)/notification-mode/$",
        RowCommentsNotificationModeView.as_view(),
        name="notification_mode",
    ),
    re_path(
        r"(?P<table_id>[0-9]+)/(?P<row_id>[0-9]+)/$",
        RowCommentsView.as_view(),
        name="list",
    ),
]
