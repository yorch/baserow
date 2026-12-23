import math
from decimal import Decimal
from typing import Any, Dict, List, Optional

import requests
from requests.exceptions import RequestException

from baserow.contrib.database.data_sync.exceptions import SyncError
from baserow.contrib.database.data_sync.models import DataSyncSyncedProperty
from baserow.contrib.database.data_sync.registries import (
    DataSyncProperty,
    DataSyncType,
)
from baserow.contrib.database.data_sync.utils import (
    SourceOption,
    compare_date,
    update_baserow_field_select_options,
)
from baserow.contrib.database.fields.models import (
    DateField,
    LongTextField,
    NumberField,
    PhoneNumberField,
    SingleSelectField,
    TextField,
)
from baserow.core.utils import ChildProgressBuilder

from .models import HubSpotContactsDataSync
from .properties import parse_iso_datetime, to_decimal

HUBSPOT_BASE_URL = "https://api.hubapi.com"
HUBSPOT_PAGE_SIZE = 50
HUBSPOT_REQUEST_TIMEOUT = 10
HUBSPOT_SUPPORTED_TYPES = (
    "string",
    "phone_number",
    "number",
    "date",
    "datetime",
    "enumeration",
)


class HubSpotProperty(DataSyncProperty):
    immutable_properties = True

    def __init__(
        self,
        key,
        name,
        initially_selected=True,
        description: str = "",
        hubspot_property: Optional[dict] = None,
    ):
        super().__init__(key, name, initially_selected=initially_selected)
        self.description = description or ""
        self.hubspot_property = hubspot_property or {}

    def _with_description(self, field):
        field.description = self.description or None
        return field

    def prepare_value(self, value, metadata=None):
        return value if value not in (None, "") else None


class HubSpotContactIDProperty(HubSpotProperty):
    unique_primary = True

    def to_baserow_field(self) -> NumberField:
        return NumberField(
            name=self.name, number_decimal_places=0, number_negative=False
        )

    def prepare_value(self, value, metadata=None):
        return to_decimal(value)

    def is_equal(self, baserow_row_value, data_sync_row_value) -> bool:
        if baserow_row_value is None or data_sync_row_value is None:
            return baserow_row_value is data_sync_row_value
        return Decimal(baserow_row_value) == Decimal(data_sync_row_value)


class HubSpotTextProperty(HubSpotProperty):
    def to_baserow_field(self) -> TextField:
        return self._with_description(TextField(name=self.name))

    def prepare_value(self, value, metadata=None):
        return "" if value is None else str(value)


class HubSpotLongTextProperty(HubSpotTextProperty):
    def to_baserow_field(self) -> LongTextField:
        return self._with_description(LongTextField(name=self.name))


class HubSpotPhoneNumberProperty(HubSpotTextProperty):
    def to_baserow_field(self) -> PhoneNumberField:
        return self._with_description(PhoneNumberField(name=self.name))


class HubSpotNumberProperty(HubSpotProperty):
    def to_baserow_field(self) -> NumberField:
        return self._with_description(
            NumberField(name=self.name, number_decimal_places=5, number_negative=True)
        )

    def prepare_value(self, value, metadata=None):
        return to_decimal(value)

    def is_equal(self, baserow_row_value, data_sync_row_value) -> bool:
        if baserow_row_value is None or data_sync_row_value is None:
            return baserow_row_value is data_sync_row_value
        return Decimal(baserow_row_value) == Decimal(data_sync_row_value)


class HubSpotDateProperty(HubSpotProperty):
    include_time = False

    def to_baserow_field(self) -> DateField:
        return self._with_description(
            DateField(
                name=self.name,
                date_format="ISO",
                date_include_time=self.include_time,
                date_time_format="24",
                date_show_tzinfo=self.include_time,
            )
        )

    def prepare_value(self, value, metadata=None):
        if value in (None, ""):
            return None
        # HubSpot dates are sometimes millisecond epoch timestamps.
        if isinstance(value, (int, float)) or str(value).isdigit():
            from datetime import datetime, timezone

            parsed = datetime.fromtimestamp(int(value) / 1000, tz=timezone.utc)
        else:
            parsed = parse_iso_datetime(value)
        return parsed if self.include_time else parsed.date()

    def is_equal(self, baserow_row_value, data_sync_row_value) -> bool:
        return compare_date(baserow_row_value, data_sync_row_value)


class HubSpotDateTimeProperty(HubSpotDateProperty):
    include_time = True


class HubSpotEnumerationProperty(HubSpotProperty):
    def to_baserow_field(self) -> SingleSelectField:
        return self._with_description(SingleSelectField(name=self.name))

    def get_metadata(self, baserow_field, existing_metadata=None):
        existing_mapping = (existing_metadata or {}).get("select_options_mapping", {})
        options = sorted(
            self.hubspot_property.get("options") or [],
            key=lambda o: o.get("displayOrder", 0) or 0,
        )
        source_options = [
            SourceOption(
                id=option["value"],
                value=option.get("label") or str(option["value"]),
                color="light-blue",
                order=index,
            )
            for index, option in enumerate(options)
            if option.get("hidden") is not True
        ]
        mapping = update_baserow_field_select_options(
            source_options, baserow_field, existing_mapping
        )
        return {"select_options_mapping": mapping}

    def prepare_value(self, value, metadata=None):
        if value in (None, ""):
            return None
        mapping = (metadata or {}).get("select_options_mapping") or {}
        return mapping.get(str(value))


class HubSpotContactsDataSyncType(DataSyncType):
    type = "hubspot_contacts"
    model_class = HubSpotContactsDataSync
    allowed_fields = ["hubspot_access_token"]
    request_serializer_field_names = ["hubspot_access_token"]
    serializer_field_names = []
    sensitive_fields = ["hubspot_access_token"]
    secret_field_dependencies = {"hubspot_access_token": []}
    extending_sync_requires_secrets = True

    @staticmethod
    def _headers(instance) -> dict:
        return {"Authorization": f"Bearer {instance.hubspot_access_token}"}

    def _request(self, instance, method, path, error_prefix, **kwargs):
        try:
            response = requests.request(
                method,
                f"{HUBSPOT_BASE_URL}{path}",
                headers=self._headers(instance),
                timeout=HUBSPOT_REQUEST_TIMEOUT,
                **kwargs,
            )
            response.raise_for_status()
            return response.json()
        except (RequestException, ValueError) as e:
            raise SyncError(f"{error_prefix}: {e}")

    def get_properties(self, instance) -> List[DataSyncProperty]:
        data = self._request(
            instance,
            "GET",
            "/crm/v3/properties/contacts",
            "Error fetching HubSpot properties",
            params={"archived": "false"},
        )

        properties: List[DataSyncProperty] = [
            HubSpotContactIDProperty("id", "Contact ID")
        ]
        for hubspot_property in data.get("results", []):
            hubspot_type = hubspot_property.get("type")
            if hubspot_type not in HUBSPOT_SUPPORTED_TYPES:
                continue
            field_type = hubspot_property.get("fieldType")
            property_class = self._get_property_class(hubspot_type, field_type)
            name = hubspot_property["name"]
            properties.append(
                property_class(
                    name,
                    hubspot_property.get("label") or name,
                    initially_selected=hubspot_property.get("groupName")
                    == "contactinformation"
                    and "hs_" not in name,
                    description=hubspot_property.get("description") or "",
                    hubspot_property=hubspot_property,
                )
            )
        return properties

    @staticmethod
    def _get_property_class(hubspot_type: str, field_type: Optional[str]):
        if hubspot_type in ("string", "phone_number"):
            if field_type == "textarea":
                return HubSpotLongTextProperty
            if field_type == "phonenumber":
                return HubSpotPhoneNumberProperty
            return HubSpotTextProperty
        return {
            "number": HubSpotNumberProperty,
            "date": HubSpotDateProperty,
            "datetime": HubSpotDateTimeProperty,
            "enumeration": HubSpotEnumerationProperty,
        }[hubspot_type]

    def get_all_rows(
        self,
        instance,
        progress_builder: Optional[ChildProgressBuilder] = None,
    ) -> List[Dict]:
        properties = {p.key: p for p in self.get_properties(instance)}
        enabled = {
            p.key: p.metadata
            for p in (
                DataSyncSyncedProperty.objects.filter(data_sync=instance)
                if instance.pk
                else []
            )
        }
        missing = [key for key in enabled if key not in properties]
        if missing:
            raise SyncError(
                f"The HubSpot properties {', '.join(sorted(missing))} no longer exist."
            )
        enabled_keys = [key for key in properties if key in enabled and key != "id"]

        total = self._request(
            instance,
            "POST",
            "/crm/v3/objects/contacts/search",
            "Error fetching HubSpot contacts",
            json={"filterGroups": [], "limit": 0},
        ).get("total", 0)
        progress = ChildProgressBuilder.build(
            progress_builder,
            child_total=max(math.ceil(total / HUBSPOT_PAGE_SIZE), 1),
        )

        rows = []
        after = None
        while True:
            params: Dict[str, Any] = {
                "limit": HUBSPOT_PAGE_SIZE,
                "archived": "false",
                "properties": ",".join(enabled_keys),
            }
            if after:
                params["after"] = after
            data = self._request(
                instance,
                "GET",
                "/crm/v3/objects/contacts",
                "Error fetching HubSpot contacts",
                params=params,
            )
            for contact in data.get("results", []):
                values = contact.get("properties") or {}
                row = {"id": properties["id"].prepare_value(contact.get("id"))}
                for key in enabled_keys:
                    row[key] = properties[key].prepare_value(
                        values.get(key), enabled.get(key)
                    )
                rows.append(row)
            progress.increment(by=1)
            after = ((data.get("paging") or {}).get("next") or {}).get("after")
            if not after:
                break
        return rows
