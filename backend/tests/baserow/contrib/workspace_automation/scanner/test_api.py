from django.shortcuts import reverse
from django.utils import timezone

import pytest
from rest_framework.status import (
    HTTP_200_OK,
    HTTP_202_ACCEPTED,
    HTTP_204_NO_CONTENT,
    HTTP_400_BAD_REQUEST,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
    HTTP_409_CONFLICT,
)

from baserow.contrib.workspace_automation.models import (
    DataScan,
    DataScanResult,
    DataScanResultExportJob,
)
from baserow.contrib.workspace_automation.scanner.handler import DataScanHandler
from baserow.core.action.registries import action_type_registry


def url(name, **kwargs):
    return reverse(f"api:workspace_automation_scanner:{name}", kwargs=kwargs)


@pytest.fixture
def staff_headers(data_fixture):
    user = data_fixture.create_user(is_staff=True)
    return user, {"HTTP_AUTHORIZATION": f"JWT {data_fixture.generate_token(user)}"}


def body(**kwargs):
    values = {"name": "IBANs", "scan_type": "pattern", "pattern": "\\N\\LDD"}
    values.update(kwargs)
    return values


@pytest.mark.django_db
def test_everything_is_staff_only(api_client, data_fixture):
    user = data_fixture.create_user()
    headers = {"HTTP_AUTHORIZATION": f"JWT {data_fixture.generate_token(user)}"}
    scan = DataScanHandler().create_scan(None, "s", "pattern", pattern="DD")
    calls = [
        api_client.get(url("scans"), **headers),
        api_client.post(url("scans"), body(), format="json", **headers),
        api_client.get(url("scan", scan_id=scan.id), **headers),
        api_client.patch(url("scan", scan_id=scan.id), {}, format="json", **headers),
        api_client.delete(url("scan", scan_id=scan.id), **headers),
        api_client.post(url("trigger", scan_id=scan.id), **headers),
        api_client.get(url("results"), **headers),
        api_client.post(url("export"), {}, format="json", **headers),
        api_client.delete(url("result", result_id=1), **headers),
        api_client.get(url("workspace_structure", workspace_id=1), **headers),
    ]
    assert [call.status_code for call in calls] == [HTTP_403_FORBIDDEN] * len(calls)
    assert DataScan.objects.count() == 1


@pytest.mark.django_db
def test_create_get_update_delete(api_client, data_fixture, staff_headers):
    user, headers = staff_headers
    response = api_client.post(
        url("scans"),
        body(frequency="daily", whole_words=False),
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    scan = response.json()
    assert scan["name"] == "IBANs"
    assert scan["pattern"] == "\\N\\LDD"
    assert scan["frequency"] == "daily"
    assert scan["whole_words"] is False
    assert scan["scan_all_workspaces"] is True
    assert scan["workspace_ids"] == [] and scan["list_items"] == []
    assert scan["results_count"] == 0 and scan["is_running"] is False
    assert scan["source_table_id"] is None and scan["last_error"] is None
    scan_id = scan["id"]

    response = api_client.get(url("scan", scan_id=scan_id), **headers)
    assert response.json()["id"] == scan_id

    response = api_client.patch(
        url("scan", scan_id=scan_id), {"name": "Renamed"}, format="json", **headers
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["name"] == "Renamed"
    assert response.json()["frequency"] == "daily"

    assert (
        api_client.delete(url("scan", scan_id=scan_id), **headers).status_code
        == HTTP_204_NO_CONTENT
    )
    for method in (api_client.get, api_client.delete):
        response = method(url("scan", scan_id=scan_id), **headers)
        assert response.status_code == HTTP_404_NOT_FOUND
        assert response.json()["error"] == "ERROR_DATA_SCAN_DOES_NOT_EXIST"


@pytest.mark.django_db
def test_create_validation_messages(api_client, data_fixture, staff_headers):
    user, headers = staff_headers
    response = api_client.post(
        url("scans"), body(pattern=None), format="json", **headers
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"
    assert response.json()["detail"]["pattern"][0]["error"] == (
        "Pattern is required for pattern scan type."
    )

    response = api_client.post(
        url("scans"),
        body(scan_type="list_of_values", pattern=None),
        format="json",
        **headers,
    )
    assert response.json()["detail"]["list_items"][0]["error"] == (
        "List items are required for list of values scan type."
    )

    response = api_client.post(
        url("scans"), body(scan_type="list_table"), format="json", **headers
    )
    assert response.json()["detail"]["source_table_id"][0]["error"] == (
        "Source table and field are required for list table scan type."
    )

    response = api_client.post(
        url("scans"), body(pattern="D" * 101), format="json", **headers
    )
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"
    response = api_client.post(
        url("scans"), body(scan_type="nope"), format="json", **headers
    )
    assert response.json()["error"] == "ERROR_REQUEST_BODY_VALIDATION"


@pytest.mark.django_db
def test_list_table_scan_and_structure(api_client, data_fixture, staff_headers):
    user, headers = staff_headers
    workspace = data_fixture.create_workspace(user=user)
    database = data_fixture.create_database_application(
        user=user, workspace=workspace, name="DB"
    )
    table = data_fixture.create_database_table(database=database, name="People")
    text = data_fixture.create_text_field(table=table, name="Email")
    data_fixture.create_boolean_field(table=table, name="Active")

    response = api_client.get(
        url("workspace_structure", workspace_id=workspace.id), **headers
    )
    assert response.status_code == HTTP_200_OK
    assert response.json() == [
        {
            "id": database.id,
            "name": "DB",
            "tables": [
                {
                    "id": table.id,
                    "name": "People",
                    "fields": [{"id": text.id, "name": "Email", "type": "text"}],
                }
            ],
        }
    ]
    response = api_client.get(url("workspace_structure", workspace_id=9999), **headers)
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_GROUP_DOES_NOT_EXIST"

    response = api_client.post(
        url("scans"),
        {
            "name": "Emails",
            "scan_type": "list_table",
            "source_table_id": table.id,
            "source_field_id": text.id,
        },
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_200_OK
    scan = response.json()
    assert scan["source_workspace_id"] == workspace.id
    assert scan["source_database_id"] == database.id
    assert scan["source_table_id"] == table.id

    response = api_client.post(
        url("scans"),
        {
            "name": "Bad",
            "scan_type": "list_table",
            "source_table_id": table.id,
            "source_field_id": 99999,
        },
        format="json",
        **headers,
    )
    assert response.json()["detail"]["source_field_id"][0]["error"] == (
        "The specified source field does not exist."
    )


@pytest.mark.django_db
def test_listing_search_and_sort(api_client, data_fixture, staff_headers):
    user, headers = staff_headers
    handler = DataScanHandler()
    handler.create_scan(user, "Bravo", "pattern", pattern="DD", frequency="daily")
    handler.create_scan(user, "Alpha", "pattern", pattern="DD")
    handler.create_scan(user, "Charlie", "list_of_values", list_items=["x"])

    names = lambda r: [s["name"] for s in r.json()["results"]]  # noqa: E731
    response = api_client.get(url("scans"), **headers)
    assert response.status_code == HTTP_200_OK
    assert names(response) == ["Charlie", "Alpha", "Bravo"]
    assert response.json()["count"] == 3
    assert names(api_client.get(url("scans") + "?search=alp", **headers)) == ["Alpha"]
    ascending = api_client.get(url("scans"), {"sorts": "+name"}, **headers)
    assert names(ascending) == ["Alpha", "Bravo", "Charlie"]
    descending = api_client.get(url("scans"), {"sorts": "-name"}, **headers)
    assert names(descending) == ["Charlie", "Bravo", "Alpha"]
    by_frequency = api_client.get(url("scans"), {"sorts": "-frequency"}, **headers)
    assert names(by_frequency)[-1] == "Bravo"
    response = api_client.get(url("scans"), {"sorts": "+nope"}, **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_running_scans_conflict_and_trigger(
    api_client,
    data_fixture,
    staff_headers,
    monkeypatch,
    django_capture_on_commit_callbacks,
):
    from baserow.contrib.workspace_automation.scanner import tasks

    user, headers = staff_headers
    scan = DataScanHandler().create_scan(user, "s", "pattern", pattern="DD")
    started = []
    monkeypatch.setattr(tasks.run_data_scan, "delay", lambda sid: started.append(sid))

    with django_capture_on_commit_callbacks(execute=True):
        response = api_client.post(url("trigger", scan_id=scan.id), **headers)
    assert response.status_code == HTTP_202_ACCEPTED
    assert response.json()["is_running"] is True
    assert started == [scan.id]

    for response in (
        api_client.post(url("trigger", scan_id=scan.id), **headers),
        api_client.patch(
            url("scan", scan_id=scan.id), {"name": "x"}, format="json", **headers
        ),
        api_client.delete(url("scan", scan_id=scan.id), **headers),
    ):
        assert response.status_code == HTTP_409_CONFLICT
        assert response.json()["error"] == "ERROR_DATA_SCAN_ALREADY_RUNNING"

    assert (
        api_client.post(url("trigger", scan_id=99999), **headers).status_code
        == HTTP_404_NOT_FOUND
    )


def make_results(data_fixture, user):
    workspace = data_fixture.create_workspace(user=user, name="WS")
    database = data_fixture.create_database_application(
        user=user, workspace=workspace, name="DB"
    )
    table = data_fixture.create_database_table(database=database, name="Tbl")
    field = data_fixture.create_text_field(table=table, name="Fld")
    handler = DataScanHandler()
    scan_a = handler.create_scan(user, "A", "pattern", pattern="DD")
    scan_b = handler.create_scan(user, "B", "pattern", pattern="DD")
    now = timezone.now()
    results = []
    for index, (scan, value) in enumerate(
        [(scan_a, "alpha"), (scan_a, "beta"), (scan_b, "gamma")]
    ):
        results.append(
            DataScanResult.objects.create(
                scan=scan,
                table=table,
                field=field,
                row_id=index + 1,
                matched_value=value,
                first_identified_on=now,
                last_identified_on=now,
            )
        )
    return scan_a, scan_b, results, table, database, workspace


@pytest.mark.django_db
def test_results_listing_filter_search_delete(api_client, data_fixture, staff_headers):
    from datetime import timedelta

    user, headers = staff_headers
    scan_a, scan_b, results, table, database, workspace = make_results(
        data_fixture, user
    )
    for index, result in enumerate(results):
        result.first_identified_on = timezone.now() + timedelta(minutes=index)
        result.save()

    response = api_client.get(url("results"), **headers)
    assert response.status_code == HTTP_200_OK
    rows = response.json()["results"]
    assert [r["matched_value"] for r in rows] == ["gamma", "beta", "alpha"]
    assert rows[0] == {
        "id": results[2].id,
        "scan_id": scan_b.id,
        "scan_name": "B",
        "workspace_name": "WS",
        "database_id": database.id,
        "database_name": "DB",
        "table_id": table.id,
        "table_name": "Tbl",
        "field_name": "Fld",
        "row_id": 3,
        "matched_value": "gamma",
        "first_identified_on": rows[0]["first_identified_on"],
        "last_identified_on": rows[0]["last_identified_on"],
    }

    response = api_client.get(url("results") + f"?scan_id={scan_a.id}", **headers)
    assert [r["matched_value"] for r in response.json()["results"]] == [
        "beta",
        "alpha",
    ]
    response = api_client.get(url("results") + "?search=GAM", **headers)
    assert [r["matched_value"] for r in response.json()["results"]] == ["gamma"]
    response = api_client.get(
        url("results"), {"sorts": "+first_identified_on"}, **headers
    )
    assert response.json()["results"][0]["matched_value"] == "alpha"

    assert (
        api_client.delete(url("result", result_id=results[0].id), **headers).status_code
        == HTTP_204_NO_CONTENT
    )
    response = api_client.delete(url("result", result_id=results[0].id), **headers)
    assert response.status_code == HTTP_404_NOT_FOUND
    assert response.json()["error"] == "ERROR_DATA_SCAN_RESULT_DOES_NOT_EXIST"

    scan = api_client.get(url("scan", scan_id=scan_a.id), **headers).json()
    assert scan["results_count"] == 1


@pytest.mark.django_db(transaction=True)
def test_export_results(api_client, data_fixture, staff_headers, tmp_path, settings):
    from django.core.files.storage import FileSystemStorage

    from baserow.core.storage import get_default_storage

    user, headers = staff_headers
    scan_a, scan_b, results, *_ = make_results(data_fixture, user)

    response = api_client.post(
        url("export"),
        {"filter_scan_id": scan_a.id, "csv_column_separator": ";"},
        format="json",
        **headers,
    )
    assert response.status_code == HTTP_202_ACCEPTED, response.json()
    job_data = response.json()
    assert job_data["type"] == "data_scan_result_export"
    assert job_data["filter_scan_id"] == scan_a.id
    assert job_data["csv_column_separator"] == ";"

    job = DataScanResultExportJob.objects.get(id=job_data["id"])
    assert job.state == "finished"
    assert job.exported_file_name.startswith("data_scan_results_")
    assert job.exported_file_name.endswith(".csv")
    assert len(job.exported_file_name) == len("data_scan_results_") + 8 + len(".csv")

    from baserow.contrib.workspace_automation.scanner.job_types import (
        get_export_file_path,
    )

    storage = get_default_storage()
    path = get_export_file_path(job.exported_file_name)
    with storage.open(path, "rb") as file:
        content = file.read()
    assert content.startswith(b"\xef\xbb\xbf")
    lines = content.decode("utf-8-sig").splitlines()
    assert lines[0] == (
        "Scan Name;Workspace Name;Database Name;Table Name;Field Name;Row ID;"
        "Matched Value;First Identified On;Last Identified On"
    )
    assert len(lines) == 3  # Header and the two results of scan A.
    assert lines[1].split(";")[0] == "A"
    assert {line.split(";")[6] for line in lines[1:]} == {"alpha", "beta"}

    # The file is removed with the job.
    from baserow.core.jobs.registries import job_type_registry

    job_type_registry.get("data_scan_result_export").before_delete(job)
    assert not storage.exists(path)
    assert FileSystemStorage is not None and tmp_path is not None and settings


@pytest.mark.django_db(transaction=True)
def test_export_without_header_and_max_one_job(api_client, data_fixture, staff_headers):
    from baserow.core.storage import get_default_storage

    user, headers = staff_headers
    make_results(data_fixture, user)
    response = api_client.post(
        url("export"), {"csv_first_row_header": False}, format="json", **headers
    )
    assert response.status_code == HTTP_202_ACCEPTED
    job = DataScanResultExportJob.objects.get()
    from baserow.contrib.workspace_automation.scanner.job_types import (
        get_export_file_path,
    )

    with get_default_storage().open(
        get_export_file_path(job.exported_file_name), "rb"
    ) as file:
        lines = file.read().decode("utf-8-sig").splitlines()
    assert len(lines) == 3

    DataScanResultExportJob.objects.update(state="pending")
    response = api_client.post(url("export"), {}, format="json", **headers)
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_MAX_JOB_COUNT_EXCEEDED"


@pytest.mark.django_db
def test_actions_are_registered_and_recorded(data_fixture, staff_headers):
    from baserow.contrib.workspace_automation.scanner.actions import (
        CreateDataScanActionType,
        DeleteDataScanActionType,
        UpdateDataScanActionType,
    )

    user, _ = staff_headers
    for action_type in (
        CreateDataScanActionType,
        UpdateDataScanActionType,
        DeleteDataScanActionType,
    ):
        assert action_type_registry.get(action_type.type) is not None
    scan = action_type_registry.get_by_type(CreateDataScanActionType).do(
        user, name="n", scan_type="pattern", pattern="DD"
    )
    assert DataScan.objects.filter(id=scan.id).exists()
    assert CreateDataScanActionType.get_long_description(
        {"scan_id": scan.id, "scan_name": "n"}
    ) == (f'Data scan "n" ({scan.id}) created')
