from django.conf import settings
from django.db import transaction

from drf_spectacular.openapi import OpenApiParameter, OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.status import HTTP_204_NO_CONTENT
from rest_framework.views import APIView

from baserow.api.decorators import map_exceptions, validate_body
from baserow.api.errors import ERROR_USER_NOT_IN_GROUP
from baserow.api.pagination import LimitOffsetPagination, PageNumberPagination
from baserow.api.schemas import get_error_schema
from baserow.api.serializers import get_example_pagination_serializer_class
from baserow.contrib.database.api.rows.errors import ERROR_ROW_DOES_NOT_EXIST
from baserow.contrib.database.api.tables.errors import ERROR_TABLE_DOES_NOT_EXIST
from baserow.contrib.database.api.views.errors import ERROR_VIEW_DOES_NOT_EXIST
from baserow.contrib.database.rows.exceptions import RowDoesNotExist
from baserow.contrib.database.table.exceptions import TableDoesNotExist
from baserow.contrib.database.views.exceptions import ViewDoesNotExist
from baserow.core.exceptions import UserNotInWorkspace

from ..actions import (
    CreateRowCommentActionType,
    DeleteRowCommentActionType,
    UpdateRowCommentActionType,
)
from ..exceptions import (
    InvalidRowCommentMentionException,
    RowCommentDoesNotExist,
    UserNotRowCommentAuthorException,
)
from ..handler import RowCommentHandler
from .errors import (
    ERROR_INVALID_COMMENT_MENTION,
    ERROR_ROW_COMMENT_DOES_NOT_EXIST,
    ERROR_USER_NOT_COMMENT_AUTHOR,
)
from .serializers import (
    RowCommentCreateSerializer,
    RowCommentSerializer,
    RowCommentsNotificationModeSerializer,
    RowCommentUpdateSerializer,
)

VIEW_PARAMETER = OpenApiParameter(
    name="view",
    location=OpenApiParameter.QUERY,
    type=OpenApiTypes.INT,
    description="Optionally the id of a view. When the user is not allowed to do "
    "this on the table, the permissions on this view are used instead.",
)


def _view_id(request: Request):
    value = request.query_params.get("view")
    try:
        return int(value) if value else None
    except ValueError:
        raise ViewDoesNotExist()


def _table_and_row_parameters(what: str):
    return [
        OpenApiParameter(
            name="table_id",
            location=OpenApiParameter.PATH,
            type=OpenApiTypes.INT,
            description=f"The table {what}.",
        ),
        OpenApiParameter(
            name="row_id",
            location=OpenApiParameter.PATH,
            type=OpenApiTypes.INT,
            description=f"The row {what}.",
        ),
        VIEW_PARAMETER,
    ]


COMMON_EXCEPTIONS = {
    UserNotInWorkspace: ERROR_USER_NOT_IN_GROUP,
    TableDoesNotExist: ERROR_TABLE_DOES_NOT_EXIST,
    RowDoesNotExist: ERROR_ROW_DOES_NOT_EXIST,
    ViewDoesNotExist: ERROR_VIEW_DOES_NOT_EXIST,
    RowCommentDoesNotExist: ERROR_ROW_COMMENT_DOES_NOT_EXIST,
    UserNotRowCommentAuthorException: ERROR_USER_NOT_COMMENT_AUTHOR,
    InvalidRowCommentMentionException: ERROR_INVALID_COMMENT_MENTION,
}


class RowCommentsView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            *_table_and_row_parameters("to list the comments of"),
            OpenApiParameter(
                name="limit", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
            ),
            OpenApiParameter(
                name="offset", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
            ),
            OpenApiParameter(
                name="page", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
            ),
            OpenApiParameter(
                name="size", location=OpenApiParameter.QUERY, type=OpenApiTypes.INT
            ),
        ],
        tags=["Database table rows"],
        operation_id="get_row_comments",
        description=(
            "Lists the comments of a row, newest first. Trashed comments are "
            "included without their message. Paginate with `limit` and `offset`, or "
            "with `page` and `size`."
        ),
        responses={
            200: get_example_pagination_serializer_class(RowCommentSerializer),
            400: get_error_schema(["ERROR_USER_NOT_IN_GROUP"]),
            404: get_error_schema(
                [
                    "ERROR_TABLE_DOES_NOT_EXIST",
                    "ERROR_ROW_DOES_NOT_EXIST",
                    "ERROR_VIEW_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @map_exceptions(COMMON_EXCEPTIONS)
    def get(self, request: Request, table_id: int, row_id: int) -> Response:
        comments = RowCommentHandler.get_comments(
            request.user,
            table_id,
            row_id,
            include_trash=True,
            view_id=_view_id(request),
        )
        limit = settings.ROW_COMMENT_PAGE_SIZE_LIMIT
        if "page" in request.query_params or "size" in request.query_params:
            paginator = PageNumberPagination(limit_page_size=limit)
        else:
            paginator = LimitOffsetPagination(limit_page_size=limit)
        page = paginator.paginate_queryset(comments, request, self)
        return paginator.get_paginated_response(
            RowCommentSerializer(page, many=True).data
        )

    @extend_schema(
        parameters=_table_and_row_parameters("to comment on"),
        tags=["Database table rows"],
        operation_id="create_row_comment",
        description="Posts a comment on a row.",
        request=RowCommentCreateSerializer,
        responses={
            200: RowCommentSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_INVALID_COMMENT_MENTION",
                ]
            ),
            404: get_error_schema(
                [
                    "ERROR_TABLE_DOES_NOT_EXIST",
                    "ERROR_ROW_DOES_NOT_EXIST",
                    "ERROR_VIEW_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @transaction.atomic
    @map_exceptions(COMMON_EXCEPTIONS)
    @validate_body(RowCommentCreateSerializer)
    def post(self, request: Request, data, table_id: int, row_id: int) -> Response:
        comment = CreateRowCommentActionType.do(
            request.user, table_id, row_id, data["message"], view_id=_view_id(request)
        )
        return Response(RowCommentSerializer(comment).data)


class RowCommentView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="table_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The table the comment is in.",
            ),
            OpenApiParameter(
                name="comment_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The comment to change.",
            ),
            VIEW_PARAMETER,
        ],
        tags=["Database table rows"],
        operation_id="update_row_comment",
        description="Edits a comment. Only its author can do this.",
        request=RowCommentUpdateSerializer,
        responses={
            200: RowCommentSerializer,
            400: get_error_schema(
                [
                    "ERROR_USER_NOT_IN_GROUP",
                    "ERROR_REQUEST_BODY_VALIDATION",
                    "ERROR_USER_NOT_COMMENT_AUTHOR",
                    "ERROR_INVALID_COMMENT_MENTION",
                ]
            ),
            404: get_error_schema(
                [
                    "ERROR_TABLE_DOES_NOT_EXIST",
                    "ERROR_ROW_COMMENT_DOES_NOT_EXIST",
                    "ERROR_VIEW_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @transaction.atomic
    @map_exceptions(COMMON_EXCEPTIONS)
    @validate_body(RowCommentUpdateSerializer)
    def patch(self, request: Request, data, table_id: int, comment_id: int) -> Response:
        comment = UpdateRowCommentActionType.do(
            request.user,
            table_id,
            comment_id,
            data["message"],
            view_id=_view_id(request),
        )
        return Response(RowCommentSerializer(comment).data)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="table_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The table the comment is in.",
            ),
            OpenApiParameter(
                name="comment_id",
                location=OpenApiParameter.PATH,
                type=OpenApiTypes.INT,
                description="The comment to delete.",
            ),
            VIEW_PARAMETER,
        ],
        tags=["Database table rows"],
        operation_id="delete_row_comment",
        description="Deletes a comment, which moves it to the trash. Only its "
        "author can do this.",
        responses={
            200: RowCommentSerializer,
            400: get_error_schema(
                ["ERROR_USER_NOT_IN_GROUP", "ERROR_USER_NOT_COMMENT_AUTHOR"]
            ),
            404: get_error_schema(
                [
                    "ERROR_TABLE_DOES_NOT_EXIST",
                    "ERROR_ROW_COMMENT_DOES_NOT_EXIST",
                    "ERROR_VIEW_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @transaction.atomic
    @map_exceptions(COMMON_EXCEPTIONS)
    def delete(self, request: Request, table_id: int, comment_id: int) -> Response:
        comment = DeleteRowCommentActionType.do(
            request.user, table_id, comment_id, view_id=_view_id(request)
        )
        return Response(RowCommentSerializer(comment).data)


class RowCommentsNotificationModeView(APIView):
    permission_classes = (IsAuthenticated,)

    @extend_schema(
        parameters=_table_and_row_parameters("to change the notification mode of"),
        tags=["Database table rows"],
        operation_id="update_row_comments_notification_mode",
        description="Chooses whether you are notified about every comment on the "
        "row or only when you are mentioned.",
        request=RowCommentsNotificationModeSerializer,
        responses={
            204: None,
            400: get_error_schema(
                ["ERROR_USER_NOT_IN_GROUP", "ERROR_REQUEST_BODY_VALIDATION"]
            ),
            404: get_error_schema(
                [
                    "ERROR_TABLE_DOES_NOT_EXIST",
                    "ERROR_ROW_DOES_NOT_EXIST",
                    "ERROR_VIEW_DOES_NOT_EXIST",
                ]
            ),
        },
    )
    @transaction.atomic
    @map_exceptions(COMMON_EXCEPTIONS)
    @validate_body(RowCommentsNotificationModeSerializer)
    def put(self, request: Request, data, table_id: int, row_id: int) -> Response:
        RowCommentHandler.update_row_comments_notification_mode(
            request.user,
            table_id,
            row_id,
            data["mode"],
            view_id=_view_id(request),
        )
        return Response(status=HTTP_204_NO_CONTENT)
