import pytest

from baserow.contrib.dashboard.data_sources.service import DashboardDataSourceService
from baserow.contrib.dashboard_charts.service_types import (
    LocalBaserowGroupedAggregateRowsUserServiceType,
)
from baserow.core.services.registries import service_type_registry


class ChartSetup:
    """A dashboard with a grouped aggregate data source, to test with."""

    def __init__(self, data_fixture):
        self.data_fixture = data_fixture
        self.user = data_fixture.create_user()
        self.workspace = data_fixture.create_workspace(user=self.user)
        self.dashboard = data_fixture.create_dashboard_application(
            user=self.user, workspace=self.workspace
        )
        self.service_type = service_type_registry.get(
            LocalBaserowGroupedAggregateRowsUserServiceType.type
        )
        self.integration = data_fixture.create_local_baserow_integration(
            application=self.dashboard, user=self.user
        )
        self.data_source = DashboardDataSourceService().create_data_source(
            self.user, self.dashboard.id, self.service_type, name="Source"
        )

    def update(self, **values):
        return DashboardDataSourceService().update_data_source(
            self.user, self.data_source.id, self.service_type, **values
        )

    @property
    def service(self):
        return self.data_source.service.specific.__class__.objects.get(
            id=self.data_source.service_id
        )

    def dispatch(self, **kwargs):
        from baserow.contrib.dashboard.data_sources.dispatch_context import (
            DashboardDispatchContext,
        )

        return DashboardDataSourceService().dispatch_data_source(
            self.user,
            self.data_source.id,
            DashboardDispatchContext(None, self.workspace, **kwargs),
        )


@pytest.fixture
def chart_setup(data_fixture):
    return ChartSetup(data_fixture)


@pytest.fixture
def tool_ctx(data_fixture):
    from baserow.core.tools import ToolContext

    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    dashboard = data_fixture.create_dashboard_application(
        workspace=workspace, name="Sales"
    )
    data_fixture.create_local_baserow_integration(
        application=dashboard, authorized_user=user
    )
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database)
    kind = data_fixture.create_text_field(table=table, name="Kind", primary=True)
    amount = data_fixture.create_number_field(table=table, name="Amount")
    model = table.get_model()
    model.objects.create(**{kind.db_column: "a", amount.db_column: 2})
    model.objects.create(**{kind.db_column: "a", amount.db_column: 3})
    model.objects.create(**{kind.db_column: "b", amount.db_column: 4})
    return ToolContext(user=user, workspace=workspace), dashboard, table, kind, amount
