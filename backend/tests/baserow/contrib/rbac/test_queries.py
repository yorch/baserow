import pytest

from baserow.contrib.database.table.models import Table
from baserow.contrib.database.table.operations import (
    ListRowsDatabaseTableOperationType,
)
from baserow.contrib.rbac.teams import SubjectReference, TeamHandler
from baserow.core.handler import CoreHandler
from baserow.core.types import PermissionCheck

from .helpers import assign, setup


def count_queries(function):
    from django.db import connection as db_connection
    from django.test.utils import CaptureQueriesContext

    with CaptureQueriesContext(db_connection) as context:
        function()
    return len(context)


@pytest.mark.django_db
def test_permission_checks_do_not_query_per_table(data_fixture):
    s = setup(data_fixture)
    ws, database = s["workspace"], s["database"]
    team = TeamHandler().create_team(
        s["admin"],
        ws,
        "Team",
        subjects=[SubjectReference(subject_id=s["viewer"].id)],
        default_role_uid="EDITOR",
    )
    assign(ws, team, "COMMENTER", s["table"])

    def run(tables):
        checks = [
            PermissionCheck(s["viewer"], ListRowsDatabaseTableOperationType.type, t)
            for t in tables
        ]
        return CoreHandler().check_multiple_permissions(checks, workspace=ws)

    few = [s["table"]]
    many = [s["table"]]
    for _ in range(15):
        table = data_fixture.create_database_table(database=database)
        assign(ws, s["viewer"], "EDITOR", table)
        many.append(table)

    few_queries = count_queries(lambda: run(few))
    many_queries = count_queries(lambda: run(many))
    assert many_queries <= few_queries + 6


@pytest.mark.django_db
def test_filter_queryset_is_one_query_regardless_of_the_roles(data_fixture):
    s = setup(data_fixture)
    ws, database = s["workspace"], s["database"]
    for _ in range(10):
        table = data_fixture.create_database_table(database=database)
        assign(ws, s["viewer"], "NO_ACCESS", table)

    def run():
        queryset = CoreHandler().filter_queryset(
            s["viewer"],
            ListRowsDatabaseTableOperationType.type,
            Table.objects.filter(database__workspace=ws),
            workspace=ws,
        )
        return list(queryset)

    queries = count_queries(run)
    assert queries <= 8
