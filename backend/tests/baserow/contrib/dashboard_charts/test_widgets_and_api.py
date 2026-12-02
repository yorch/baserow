import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_400_BAD_REQUEST,
    HTTP_404_NOT_FOUND,
)

from baserow.contrib.dashboard.widgets.exceptions import WidgetImproperlyConfigured
from baserow.contrib.dashboard.widgets.service import WidgetService
from baserow.contrib.dashboard_charts.models import (
    ChartSeriesConfig,
    ChartWidget,
    PieChartSeriesConfig,
    PieChartWidget,
)
from baserow.test_utils.helpers import AnyInt


def _setup_dashboard(data_fixture):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    dashboard = data_fixture.create_dashboard_application(
        user=user, workspace=workspace
    )
    data_fixture.create_local_baserow_integration(application=dashboard, user=user)
    database = data_fixture.create_database_application(workspace=workspace)
    table = data_fixture.create_database_table(database=database)
    field = data_fixture.create_number_field(table=table)
    return user, dashboard, table, field


def _configure(user, widget, table, field, series=1):
    from baserow.contrib.dashboard.data_sources.service import (
        DashboardDataSourceService,
    )

    service_type = widget.data_source.service.specific.get_type()
    DashboardDataSourceService().update_data_source(
        user,
        widget.data_source_id,
        service_type,
        table_id=table.id,
        service_aggregation_series=[
            {"field_id": field.id, "aggregation_type": "sum"},
            {"field_id": field.id, "aggregation_type": "max"},
        ][:series],
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "widget_type,model",
    [("chart", ChartWidget), ("pie_chart", PieChartWidget)],
)
def test_create_and_delete_widget(data_fixture, widget_type, model):
    user, dashboard, table, field = _setup_dashboard(data_fixture)
    widget = WidgetService().create_widget(user, widget_type, dashboard.id, title="W")
    assert isinstance(widget.specific, model)
    assert widget.data_source.service.specific.get_type().type == (
        "local_baserow_grouped_aggregate_rows"
    )
    assert widget.data_source.name == "WidgetDataSource"
    second = WidgetService().create_widget(user, widget_type, dashboard.id, title="W2")
    assert second.data_source.name != widget.data_source.name

    data_source_id = widget.data_source_id
    WidgetService().delete_widget(user, widget.id)
    from baserow.contrib.dashboard.data_sources.models import DashboardDataSource

    assert not DashboardDataSource.objects.filter(id=data_source_id).exists()


@pytest.mark.django_db
def test_series_config_crud_and_validation(data_fixture):
    user, dashboard, table, field = _setup_dashboard(data_fixture)
    widget = WidgetService().create_widget(user, "chart", dashboard.id, title="W")
    _configure(user, widget, table, field, series=2)
    ids = list(
        widget.data_source.service.specific.service_aggregation_series.values_list(
            "id", flat=True
        )
    )
    assert len(ids) == 2

    updated = WidgetService().update_widget(
        user,
        widget.id,
        series_config=[
            {
                "series_id": ids[0],
                "series_chart_type": "Line",
                "series_color": "#ff0000",
            }
        ],
    )
    configs = ChartSeriesConfig.objects.filter(widget_id=widget.id)
    assert configs.count() == 1
    assert configs[0].series_chart_type == "Line"
    assert configs[0].series_color == "#ff0000"
    assert updated.new_values["series_config"][0]["series_id"] == ids[0]

    # Omitting the color keeps it, an unknown series id is refused.
    WidgetService().update_widget(
        user,
        widget.id,
        series_config=[
            {"series_id": ids[0], "series_chart_type": "Bar"},
            {"series_id": ids[1], "series_chart_type": "Bar"},
        ],
    )
    assert ChartSeriesConfig.objects.get(series_id=ids[0]).series_color == "#ff0000"
    assert ChartSeriesConfig.objects.filter(widget_id=widget.id).count() == 2

    with pytest.raises(WidgetImproperlyConfigured):
        WidgetService().update_widget(
            user,
            widget.id,
            series_config=[{"series_id": 999999, "series_chart_type": "Bar"}],
        )
    with pytest.raises(WidgetImproperlyConfigured):
        WidgetService().update_widget(
            user,
            widget.id,
            series_config=[
                {"series_id": ids[0], "series_chart_type": "Bar"},
                {"series_id": ids[0], "series_chart_type": "Bar"},
            ],
        )


@pytest.mark.django_db
def test_widget_api_serialization_and_series_validation(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    workspace = data_fixture.create_workspace(user=user)
    dashboard = data_fixture.create_dashboard_application(
        user=user, workspace=workspace
    )
    data_fixture.create_local_baserow_integration(application=dashboard, user=user)

    response = api_client.post(
        f"/api/dashboard/{dashboard.id}/widgets/",
        {"title": "Pie", "type": "pie_chart", "default_series_chart_type": "Doughnut"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK, response.json()
    body = response.json()
    assert body["type"] == "pie_chart"
    assert body["series_config"] == []
    assert body["default_series_chart_type"] == "Doughnut"
    assert body["data_source_id"] == AnyInt()

    response = api_client.patch(
        f"/api/dashboard/widgets/{body['id']}/",
        {"series_config": [{"series_id": 1, "series_chart_type": "NOPE"}]},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_widget_export_import_round_trip(data_fixture):
    from baserow.core.handler import CoreHandler

    user, dashboard, table, field = _setup_dashboard(data_fixture)
    widget = WidgetService().create_widget(user, "pie_chart", dashboard.id, title="W")
    _configure(user, widget, table, field, series=1)
    series_id = (
        widget.data_source.service.specific.service_aggregation_series.first().id
    )
    WidgetService().update_widget(
        user,
        widget.id,
        series_config=[
            {
                "series_id": series_id,
                "series_chart_type": "Doughnut",
                "series_color": "#00ff00",
            }
        ],
    )

    duplicated = CoreHandler().duplicate_application(user, dashboard)
    new_widget = duplicated.widget_set.get().specific
    configs = PieChartSeriesConfig.objects.filter(widget_id=new_widget.id)
    assert configs.count() == 1
    config = configs[0]
    assert config.series_id != series_id
    assert config.series_color == "#00ff00"
    assert config.series_chart_type == "Doughnut"
    assert new_widget.data_source_id != widget.data_source_id


@pytest.mark.django_db
def test_show_logo_endpoint(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    workspace = data_fixture.create_workspace(user=user)
    dashboard = data_fixture.create_dashboard_application(
        user=user, workspace=workspace
    )
    url = f"/api/dashboard/{dashboard.id}/premium/"
    headers = {"HTTP_AUTHORIZATION": f"JWT {token}"}

    response = api_client.patch(url, {"show_logo": False}, format="json", **headers)
    assert response.status_code == HTTP_200_OK, response.json()
    dashboard.refresh_from_db()
    assert dashboard.show_logo is False

    response = api_client.patch(url, {"show_logo": "x"}, format="json", **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST

    response = api_client.patch(
        "/api/dashboard/99999/premium/", {"show_logo": True}, format="json", **headers
    )
    assert response.status_code == HTTP_404_NOT_FOUND

    other_user, other_token = data_fixture.create_user_and_token()
    response = api_client.patch(
        url,
        {"show_logo": True},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {other_token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_USER_NOT_IN_GROUP"
