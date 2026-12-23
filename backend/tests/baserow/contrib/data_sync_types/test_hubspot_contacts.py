from datetime import date, datetime, timezone
from decimal import Decimal

import pytest
import requests
import responses
from responses import matchers

from baserow.contrib.data_sync_types.models import HubSpotContactsDataSync
from baserow.contrib.database.data_sync.exceptions import (
    DataSyncCredentialRequired,
    SyncError,
)
from baserow.contrib.database.data_sync.handler import DataSyncHandler
from baserow.contrib.database.data_sync.models import DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import data_sync_type_registry
from baserow.contrib.database.fields.models import (
    LongTextField,
    NumberField,
    PhoneNumberField,
    SingleSelectField,
    TextField,
)

BASE = "https://api.hubapi.com"

PROPERTIES = {
    "results": [
        {
            "name": "firstname",
            "label": "First Name",
            "description": "The first name",
            "type": "string",
            "fieldType": "text",
            "groupName": "contactinformation",
        },
        {
            "name": "notes",
            "label": "Notes",
            "type": "string",
            "fieldType": "textarea",
            "groupName": "other",
        },
        {
            "name": "phone",
            "label": "Phone",
            "type": "string",
            "fieldType": "phonenumber",
            "groupName": "contactinformation",
        },
        {
            "name": "hs_score",
            "label": "Score",
            "type": "number",
            "fieldType": "number",
            "groupName": "contactinformation",
        },
        {
            "name": "birthday",
            "label": "Birthday",
            "type": "date",
            "fieldType": "date",
            "groupName": "contactinformation",
        },
        {
            "name": "createdate",
            "label": "Create date",
            "type": "datetime",
            "fieldType": "date",
            "groupName": "contactinformation",
        },
        {
            "name": "lifecyclestage",
            "label": "Lifecycle",
            "type": "enumeration",
            "fieldType": "select",
            "groupName": "contactinformation",
            "options": [
                {"label": "Lead", "value": "lead", "displayOrder": 1},
                {"label": "Customer", "value": "customer", "displayOrder": 0},
            ],
        },
        {
            "name": "bool",
            "label": "Bool",
            "type": "bool",
            "fieldType": "booleancheckbox",
        },
    ]
}


def _instance():
    return HubSpotContactsDataSync(hubspot_access_token="token")


def _add_properties():
    responses.add(responses.GET, f"{BASE}/crm/v3/properties/contacts", json=PROPERTIES)


@pytest.mark.django_db
@responses.activate
def test_hubspot_properties():
    _add_properties()
    properties = data_sync_type_registry.get("hubspot_contacts").get_properties(
        _instance()
    )
    assert [p.key for p in properties] == [
        "id",
        "firstname",
        "notes",
        "phone",
        "hs_score",
        "birthday",
        "createdate",
        "lifecyclestage",
    ]
    assert properties[0].unique_primary
    assert isinstance(properties[0].to_baserow_field(), NumberField)
    by_key = {p.key: p for p in properties}
    assert isinstance(by_key["firstname"].to_baserow_field(), TextField)
    assert by_key["firstname"].to_baserow_field().description == "The first name"
    assert isinstance(by_key["notes"].to_baserow_field(), LongTextField)
    assert isinstance(by_key["phone"].to_baserow_field(), PhoneNumberField)
    assert isinstance(by_key["hs_score"].to_baserow_field(), NumberField)
    assert by_key["birthday"].to_baserow_field().date_include_time is False
    assert by_key["createdate"].to_baserow_field().date_include_time is True
    assert isinstance(by_key["lifecyclestage"].to_baserow_field(), SingleSelectField)
    # Only the contact information group without `hs_` is initially selected.
    assert by_key["firstname"].initially_selected is True
    assert by_key["hs_score"].initially_selected is False
    assert by_key["notes"].initially_selected is False
    assert responses.calls[0].request.headers["Authorization"] == "Bearer token"


@pytest.mark.django_db
@responses.activate
def test_hubspot_sync_rows_and_select_options(data_fixture):
    _add_properties()
    responses.add(
        responses.POST,
        f"{BASE}/crm/v3/objects/contacts/search",
        json={"total": 2},
        match=[matchers.json_params_matcher({"filterGroups": [], "limit": 0})],
    )
    responses.add(
        responses.GET,
        f"{BASE}/crm/v3/objects/contacts",
        json={
            "results": [
                {
                    "id": "1",
                    "properties": {
                        "firstname": "Ann",
                        "birthday": "2000-05-01",
                        "createdate": "2024-01-01T10:00:00.000Z",
                        "lifecyclestage": "lead",
                        "hs_score": "4.5",
                    },
                }
            ],
            "paging": {"next": {"after": "cursor-1"}},
        },
        match=[matchers.query_param_matcher({}, strict_match=False)],
    )
    responses.add(
        responses.GET,
        f"{BASE}/crm/v3/objects/contacts",
        json={
            "results": [
                {
                    "id": "2",
                    "properties": {
                        "firstname": None,
                        "birthday": None,
                        "createdate": None,
                        "lifecyclestage": "unknown",
                        "hs_score": "",
                    },
                }
            ]
        },
        match=[matchers.query_param_matcher({"after": "cursor-1"}, strict_match=False)],
    )

    user = data_fixture.create_user()
    database = data_fixture.create_database_application(user=user)
    handler = DataSyncHandler()
    data_sync = handler.create_data_sync_table(
        user=user,
        database=database,
        table_name="HubSpot",
        type_name="hubspot_contacts",
        synced_properties=[
            "id",
            "firstname",
            "birthday",
            "createdate",
            "lifecyclestage",
        ],
        hubspot_access_token="token",
    )

    # Syncing more properties requires the token to be provided again.
    with pytest.raises(DataSyncCredentialRequired):
        handler.update_data_sync_table(
            user=user,
            data_sync=data_sync,
            synced_properties=[
                "id",
                "firstname",
                "birthday",
                "createdate",
                "lifecyclestage",
                "notes",
            ],
        )

    handler.sync_data_sync_table(user=user, data_sync=data_sync)
    data_sync.refresh_from_db()
    assert data_sync.last_error is None

    # Only the enabled properties are requested.
    contacts_calls = [
        c
        for c in responses.calls
        if c.request.method == "GET"
        and c.request.url.split("?")[0].endswith("/objects/contacts")
    ]
    assert "properties=firstname%2Cbirthday%2Ccreatedate%2Clifecyclestage" in (
        contacts_calls[0].request.url
    )
    assert "after=cursor-1" in contacts_calls[1].request.url

    synced = {
        p.key: p for p in DataSyncSyncedProperty.objects.filter(data_sync=data_sync)
    }
    select_field = synced["lifecyclestage"].field.specific
    options = {o.value: o for o in select_field.select_options.all()}
    assert set(options) == {"Lead", "Customer"}
    assert options["Customer"].order == 0
    assert synced["lifecyclestage"].metadata["select_options_mapping"] == {
        "lead": options["Lead"].id,
        "customer": options["Customer"].id,
    }

    model = data_sync.table.get_model()
    rows = list(model.objects.all().order_by("id"))

    def value(row, key):
        return getattr(row, f"field_{synced[key].field_id}")

    assert value(rows[0], "id") == Decimal("1")
    assert value(rows[0], "firstname") == "Ann"
    assert value(rows[0], "birthday") == date(2000, 5, 1)
    assert value(rows[0], "createdate") == datetime(2024, 1, 1, 10, tzinfo=timezone.utc)
    assert value(rows[0], "lifecyclestage").id == options["Lead"].id
    assert value(rows[1], "firstname") == ""
    assert value(rows[1], "birthday") is None
    assert value(rows[1], "lifecyclestage") is None


@pytest.mark.django_db
@responses.activate
def test_hubspot_errors(data_fixture):
    data_sync_type = data_sync_type_registry.get("hubspot_contacts")
    responses.add(responses.GET, f"{BASE}/crm/v3/properties/contacts", status=401)
    with pytest.raises(SyncError, match="Error fetching HubSpot properties"):
        data_sync_type.get_properties(_instance())

    responses.replace(
        responses.GET,
        f"{BASE}/crm/v3/properties/contacts",
        body=requests.ConnectionError("down"),
    )
    with pytest.raises(SyncError, match="Error fetching HubSpot properties: down"):
        data_sync_type.get_properties(_instance())

    responses.replace(
        responses.GET, f"{BASE}/crm/v3/properties/contacts", json=PROPERTIES
    )
    responses.add(responses.POST, f"{BASE}/crm/v3/objects/contacts/search", status=500)
    with pytest.raises(SyncError, match="Error fetching HubSpot contacts"):
        data_sync_type.get_all_rows(_instance())


@pytest.mark.django_db
@responses.activate
def test_hubspot_enabled_property_removed_raises_sync_error(data_fixture):
    _add_properties()
    user = data_fixture.create_user()
    database = data_fixture.create_database_application(user=user)
    data_sync = DataSyncHandler().create_data_sync_table(
        user=user,
        database=database,
        table_name="HubSpot",
        type_name="hubspot_contacts",
        synced_properties=["id", "firstname"],
        hubspot_access_token="token",
    )
    # A synced property that doesn't exist in HubSpot anymore.
    DataSyncSyncedProperty.objects.filter(data_sync=data_sync, key="firstname").update(
        key="deleted_property"
    )
    with pytest.raises(SyncError, match="deleted_property"):
        data_sync_type_registry.get("hubspot_contacts").get_all_rows(data_sync.specific)


@pytest.mark.django_db
def test_hubspot_token_not_serialized():
    data_sync_type = data_sync_type_registry.get("hubspot_contacts")
    assert data_sync_type.serializer_field_names == []
    assert data_sync_type.sensitive_fields == ["hubspot_access_token"]
