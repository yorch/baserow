from django.test.utils import override_settings
from django.urls import reverse

import pytest
import responses
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from baserow.contrib.data_sync_types.notification_types import (
    PeriodicDataSyncDeactivatedNotificationType,
    TwoWaySyncDeactivatedNotificationType,
    TwoWaySyncUpdateFailedNotificationType,
)
from baserow.core.notifications.models import Notification
from baserow.core.notifications.registries import notification_type_registry


def _notification(data_fixture, type_name, data):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    notification = Notification.objects.create(
        type=type_name, data=data, workspace=workspace
    )
    return notification


DATA = {
    "data_sync_id": 1,
    "table_name": "My table",
    "table_id": 2,
    "database_id": 3,
}


@pytest.mark.django_db
@override_settings(BASEROW_ENTERPRISE_MAX_PERIODIC_DATA_SYNC_CONSECUTIVE_ERRORS=4)
def test_periodic_deactivated_email_strings(data_fixture):
    notification = _notification(
        data_fixture,
        "periodic_data_sync_deactivated",
        {**DATA, "deactivation_reason": "FAILURE"},
    )
    notification_type = notification_type_registry.get("periodic_data_sync_deactivated")
    assert isinstance(notification_type, PeriodicDataSyncDeactivatedNotificationType)
    assert notification_type.has_web_frontend_route is True
    assert (
        notification_type.get_notification_title_for_email(notification, {})
        == "My table periodic data sync has been deactivated."
    )
    assert notification_type.get_notification_description_for_email(
        notification, {}
    ) == (
        "The periodic data sync failed more than 4 consecutive times and was "
        "therefore deactivated."
    )


@pytest.mark.django_db
def test_two_way_notifications_email_strings(data_fixture):
    failed = _notification(
        data_fixture, "two_way_sync_update_failed", {**DATA, "error": "It broke"}
    )
    failed_type = notification_type_registry.get("two_way_sync_update_failed")
    assert isinstance(failed_type, TwoWaySyncUpdateFailedNotificationType)
    assert (
        failed_type.get_notification_title_for_email(failed, {})
        == "My table two-way sync update failed."
    )
    assert failed_type.get_notification_description_for_email(failed, {}) == "It broke"

    deactivated = _notification(data_fixture, "two_way_sync_deactivated", DATA)
    deactivated_type = notification_type_registry.get("two_way_sync_deactivated")
    assert isinstance(deactivated_type, TwoWaySyncDeactivatedNotificationType)
    assert deactivated_type.has_web_frontend_route is True
    assert (
        deactivated_type.get_notification_title_for_email(deactivated, {})
        == "My table two-way sync deactivated."
    )
    assert "Please manually sync" in (
        deactivated_type.get_notification_description_for_email(deactivated, {})
    )


@pytest.mark.django_db
@responses.activate
def test_create_and_update_via_api_keeps_secrets_write_only(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    database = data_fixture.create_database_application(user=user)
    responses.add(
        responses.GET,
        "https://gitlab.com/api/v4/projects/1/issues",
        json=[],
    )

    response = api_client.post(
        reverse("api:database:data_sync:list", kwargs={"database_id": database.id}),
        {
            "synced_properties": ["id"],
            "table_name": "GitLab",
            "type": "gitlab_issues",
            "gitlab_url": "https://gitlab.com",
            "gitlab_project_id": "1",
            "gitlab_access_token": "secret-token",
        },
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK, response.json()
    data_sync_id = response.json()["data_sync"]["id"]
    assert "gitlab_access_token" not in response.json()["data_sync"]

    url = reverse("api:database:data_sync:item", kwargs={"data_sync_id": data_sync_id})
    response = api_client.get(url, HTTP_AUTHORIZATION=f"JWT {token}")
    assert response.status_code == HTTP_200_OK
    assert "gitlab_access_token" not in response.json()
    assert response.json()["gitlab_project_id"] == "1"
    assert response.json()["gitlab_url"] == "https://gitlab.com"

    # The URL can't change without supplying the token again.
    response = api_client.patch(
        url,
        {"synced_properties": ["id"], "gitlab_url": "https://other.example.com"},
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert response.json()["error"] == "ERROR_DATA_SYNC_CREDENTIAL_REQUIRED"


@pytest.mark.django_db
def test_local_baserow_table_api_sets_authorized_user(api_client, data_fixture):
    user, token = data_fixture.create_user_and_token()
    other_user = data_fixture.create_user()
    database = data_fixture.create_database_application(user=user)
    source = data_fixture.create_database_table(user=user, database=database)
    data_fixture.create_text_field(table=source, primary=True)

    response = api_client.post(
        reverse("api:database:data_sync:list", kwargs={"database_id": database.id}),
        {
            "synced_properties": ["id"],
            "table_name": "Synced",
            "type": "local_baserow_table",
            "source_table_id": source.id,
            "authorized_user_id": other_user.id,
        },
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_200_OK, response.json()
    data_sync_id = response.json()["data_sync"]["id"]
    response = api_client.get(
        reverse("api:database:data_sync:item", kwargs={"data_sync_id": data_sync_id}),
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    body = response.json()
    assert body["source_table_id"] == source.id
    assert body["source_table_view_id"] is None
    assert "authorized_user_id" not in body

    from baserow.contrib.data_sync_types.models import LocalBaserowTableDataSync

    assert LocalBaserowTableDataSync.objects.get().authorized_user_id == user.id

    # The source table is required.
    response = api_client.post(
        reverse("api:database:data_sync:list", kwargs={"database_id": database.id}),
        {
            "synced_properties": ["id"],
            "table_name": "Synced",
            "type": "local_baserow_table",
        },
        format="json",
        HTTP_AUTHORIZATION=f"JWT {token}",
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
