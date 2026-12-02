from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.db.models import QuerySet

from loguru import logger
from rest_framework import serializers

from baserow.api.exceptions import RequestBodyValidationException
from baserow.contrib.database.fields.exceptions import FieldDoesNotExist
from baserow.contrib.database.fields.handler import FieldHandler
from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.database.rows.actions import CreateRowsActionType
from baserow.contrib.database.rows.operations import ReadDatabaseRowOperationType
from baserow.contrib.database.search.handler import SearchHandler
from baserow.contrib.database.table.exceptions import TableDoesNotExist
from baserow.contrib.database.table.service import TableService
from baserow.contrib.sso.models import (
    LocalBaserowPasswordAppAuthProvider,
    LocalBaserowUserSource,
)
from baserow.core.action.registries import action_type_registry
from baserow.core.app_auth_providers.handler import AppAuthProviderHandler
from baserow.core.exceptions import PermissionException
from baserow.core.handler import CoreHandler
from baserow.core.integrations.handler import IntegrationHandler
from baserow.core.trash.handler import TrashHandler
from baserow.core.user.exceptions import UserNotFound
from baserow.core.user_sources.exceptions import UserSourceImproperlyConfigured
from baserow.core.user_sources.registries import UserSourceCount, UserSourceType
from baserow.core.user_sources.types import UserSourceDict
from baserow.core.user_sources.user_source_user import UserSourceUser

EMAIL_FIELD_TYPES = ["email", "text", "long_text"]
NAME_FIELD_TYPES = ["email", "text", "long_text", "number", "uuid"]
ROLE_FIELD_TYPES = ["text", "single_select", "formula"]
# The types of fields a new user's name can be written to.
WRITABLE_NAME_FIELD_TYPES = ["email", "text", "long_text"]

FIELD_PROPERTIES = {
    # name of the property: (allowed types, label used in the messages)
    "email_field": (EMAIL_FIELD_TYPES, "email"),
    "name_field": (NAME_FIELD_TYPES, "name"),
    "role_field": (ROLE_FIELD_TYPES, "a role"),
}


def _invalid(key: str, detail: str, code: str) -> RequestBodyValidationException:
    return RequestBodyValidationException({key: [{"detail": detail, "code": code}]})


class LocalBaserowUserSourceType(UserSourceType):
    """
    A user source whose users are the rows of a Baserow table.
    """

    type = "local_baserow"
    model_class = LocalBaserowUserSource
    integration_type = "local_baserow"
    # A different table is another set of users.
    properties_requiring_user_recount = ["table"]

    class SerializedDict(UserSourceDict):
        table_id: int
        email_field_id: int
        name_field_id: int
        role_field_id: int

    allowed_fields = ["table", "email_field", "name_field", "role_field"]
    serializer_field_names = [
        "table_id",
        "email_field_id",
        "name_field_id",
        "role_field_id",
    ]
    serializer_field_overrides = {
        "table_id": serializers.IntegerField(
            required=False,
            allow_null=True,
            help_text="The id of the table the users are read from.",
        ),
        "email_field_id": serializers.IntegerField(
            required=False,
            allow_null=True,
            help_text="The id of the field that holds the email address.",
        ),
        "name_field_id": serializers.IntegerField(
            required=False,
            allow_null=True,
            help_text="The id of the field that holds the name.",
        ),
        "role_field_id": serializers.IntegerField(
            required=False,
            allow_null=True,
            help_text="The id of the field that holds the role.",
        ),
    }

    # -- Configuration ---------------------------------------------------------

    def enhance_queryset(self, queryset):
        return queryset.select_related(
            "table__database__workspace",
            "email_field",
            "name_field",
            "role_field",
            "integration",
        )

    def gen_uid(self, user_source: LocalBaserowUserSource) -> str:
        """
        The uid changes when what identifies a user changes, so that the tokens of
        the users of the previous configuration are invalidated.
        """

        return (
            f"{user_source.id}_{user_source.table_id or 0}"
            f"_{user_source.email_field_id or 0}_{user_source.role_field_id or 0}"
        )

    def is_configured(self, user_source: LocalBaserowUserSource) -> bool:
        """
        :return: Whether the user source has everything it needs to read its users,
            and what it needs hasn't been trashed.
        """

        if not (
            user_source.table_id
            and user_source.name_field_id
            and user_source.email_field_id
            and user_source.integration_id
        ):
            return False

        integration = user_source.integration
        table = user_source.table
        if integration is None or table is None:
            return False

        if (
            integration.trashed
            or table.trashed
            or TrashHandler.item_has_a_trashed_parent(table, check_item_also=True)
        ):
            return False

        for field in (
            user_source.email_field,
            user_source.name_field,
            user_source.role_field,
        ):
            if field is not None and field.trashed:
                return False

        return IntegrationHandler().is_integration_usable(
            integration, application_id=user_source.application_id
        )

    def prepare_values(
        self,
        values: Dict[str, Any],
        user: AbstractUser,
        instance: Optional[LocalBaserowUserSource] = None,
    ) -> Dict[str, Any]:
        values = super().prepare_values(values, user, instance)

        table = instance.table if instance else None
        table_changed = False
        if "table_id" in values:
            table_id = values.pop("table_id")
            if table_id is None:
                table = None
            else:
                try:
                    table = TableService().get_table(user, table_id)
                except (TableDoesNotExist, PermissionException):
                    # Both answer the same so that nothing is revealed about the
                    # tables the user can't access.
                    raise _invalid(
                        "table_id",
                        f"The table with ID {table_id} doesn't exist",
                        "invalid_table",
                    )
            values["table"] = table
            table_changed = (table.id if table else None) != (
                instance.table_id if instance else None
            )

        integration = (
            values["integration"]
            if "integration" in values
            else (instance.integration if instance else None)
        )
        if table is not None and integration is not None and "table" in values:
            workspace_id = IntegrationHandler().get_integration_workspace_id(
                integration
            )
            if table.database.workspace_id != workspace_id:
                raise _invalid(
                    "table_id",
                    f"The table with ID {table.id} is not related to the given "
                    "workspace.",
                    "invalid_table",
                )

        for property_name, (allowed_types, label) in FIELD_PROPERTIES.items():
            key = f"{property_name}_id"
            if key in values:
                field_id = values.pop(key)
                values[property_name] = self._get_field(
                    key, field_id, table, allowed_types, label
                )
            elif table_changed and instance is not None:
                # A field of the previous table can't be used with the new one.
                current = getattr(instance, property_name)
                if current is not None:
                    values[property_name] = None

        return values

    def _get_field(self, key, field_id, table, allowed_types, label):
        if field_id is None:
            return None
        if table is None:
            raise _invalid(
                key,
                "Please select a table before selecting this field.",
                "missing_table",
            )
        try:
            field = FieldHandler().get_field(field_id)
        except FieldDoesNotExist:
            raise _invalid(
                key, f"The field with ID {field_id} doesn't exist.", "invalid_field"
            )
        if field.table_id != table.id:
            raise _invalid(
                key,
                f"The field with ID {field_id} is not related to the given table.",
                "invalid_field",
            )
        if field_type_registry.get_by_model(field.specific_class).type not in (
            allowed_types
        ):
            raise _invalid(
                key, f"This field type can't be used as {label}.", "invalid_field"
            )
        return field

    def after_update(
        self,
        user: AbstractUser,
        user_source: LocalBaserowUserSource,
        values: Dict[str, Any],
        trigger_user_count_update: bool = False,
    ):
        for provider in AppAuthProviderHandler.list_app_auth_providers_for_user_source(
            user_source
        ):
            provider.get_type().after_user_source_update(user, provider, user_source)

        super().after_update(
            user,
            user_source,
            values,
            trigger_user_count_update=trigger_user_count_update,
        )

    # -- Import / export -------------------------------------------------------

    def deserialize_property(
        self,
        prop_name: str,
        value: Any,
        id_mapping: Dict[str, Any],
        files_zip=None,
        storage=None,
        cache=None,
        **kwargs,
    ) -> Any:
        mapping_names = {
            "table_id": "database_tables",
            "email_field_id": "database_fields",
            "name_field_id": "database_fields",
            "role_field_id": "database_fields",
        }
        mapping_name = mapping_names.get(prop_name)
        if mapping_name and value is not None and mapping_name in id_mapping:
            # An import can land in another workspace, where an id that isn't part
            # of the import would point at something the importer can't see.
            config = kwargs.get("import_export_config")
            unmapped = (
                value if getattr(config, "keeps_unmapped_references", False) else None
            )
            return id_mapping[mapping_name].get(value, unmapped)

        return super().deserialize_property(
            prop_name,
            value,
            id_mapping,
            files_zip=files_zip,
            storage=storage,
            cache=cache,
            **kwargs,
        )

    # -- Reading users ---------------------------------------------------------

    def get_password_provider(
        self, user_source: LocalBaserowUserSource
    ) -> Optional[LocalBaserowPasswordAppAuthProvider]:
        for provider in AppAuthProviderHandler.list_app_auth_providers_for_user_source(
            user_source
        ):
            if isinstance(provider, LocalBaserowPasswordAppAuthProvider):
                return provider
        return None

    def get_user_model_field_ids(self, user_source: LocalBaserowUserSource):
        """
        :return: The ids of the fields the users are made of.
        """

        field_ids = [user_source.email_field_id, user_source.name_field_id]
        if user_source.role_field_id:
            field_ids.append(user_source.role_field_id)
        return field_ids

    def get_user_model(
        self, user_source: LocalBaserowUserSource, with_password: bool = False
    ):
        """
        :param with_password: Whether the password field of the password provider is
            part of the model.
        :raises ImproperlyConfigured: When the user source can't be read.
        :return: The model of the rows of the user table.
        """

        if not self.is_configured(user_source):
            raise ImproperlyConfigured("The user source is not configured.")

        field_ids = self.get_user_model_field_ids(user_source)
        if with_password:
            provider = self.get_password_provider(user_source)
            if provider is not None:
                field_ids += provider.get_type().get_user_model_field_ids(provider)

        return user_source.table.get_model(field_ids=field_ids)

    def _get_reader(self, user_source: LocalBaserowUserSource):
        """
        :return: The subject whose permissions are used to read the users, or `None`
            when the users can't be read.
        """

        if not self.is_configured(user_source):
            return None
        subject = user_source.integration.specific.authorized_subject
        if subject is None:
            return None
        try:
            CoreHandler().check_permissions(
                subject,
                ReadDatabaseRowOperationType.type,
                workspace=user_source.table.database.workspace,
                context=user_source.table,
            )
        except PermissionException:
            return None
        return subject

    def _field_name(self, field_id: int) -> str:
        return f"field_{field_id}"

    def _stringify(self, value) -> str:
        return "" if value is None else str(value)

    def get_role(self, user_source: LocalBaserowUserSource, row) -> str:
        if user_source.role_field_id:
            value = getattr(row, self._field_name(user_source.role_field_id), None)
            if value is not None:
                # A single select holds an option.
                value = getattr(value, "value", value)
                return str(value).strip()
        return self.get_default_user_role(user_source)

    def _build_user(self, user_source: LocalBaserowUserSource, row) -> UserSourceUser:
        return UserSourceUser(
            user_source,
            row,
            row.id,
            self._stringify(getattr(row, self._field_name(user_source.name_field_id))),
            self._stringify(getattr(row, self._field_name(user_source.email_field_id))),
            self.get_role(user_source, row),
        )

    def list_users(
        self, user_source: LocalBaserowUserSource, count: int = 5, search: str = ""
    ) -> Iterable[UserSourceUser]:
        if self._get_reader(user_source) is None:
            return []

        model = self.get_user_model(user_source)
        queryset = model.objects.all()
        if search:
            queryset = queryset.search_all_fields(
                search,
                search_mode=SearchHandler.get_default_search_mode_for_table(
                    user_source.table
                ),
            )
        return [
            self._build_user(user_source, row)
            for row in queryset.order_by("id")[:count]
        ]

    def get_user(self, user_source: LocalBaserowUserSource, **kwargs) -> UserSourceUser:
        if self._get_reader(user_source) is None:
            raise UserNotFound()

        model = self.get_user_model(user_source)
        queryset = model.objects.all()
        if "user_id" in kwargs:
            queryset = queryset.filter(id=kwargs["user_id"])
        elif "email" in kwargs:
            queryset = queryset.filter(
                **{
                    f"{self._field_name(user_source.email_field_id)}__iexact": kwargs[
                        "email"
                    ]
                }
            )
        else:
            raise UserNotFound()

        row = queryset.order_by("id").first()
        if row is None:
            raise UserNotFound()
        return self._build_user(user_source, row)

    def get_roles(self, user_source: LocalBaserowUserSource) -> List[str]:
        default_roles = [self.get_default_user_role(user_source)]
        if not user_source.role_field_id or self._get_reader(user_source) is None:
            return default_roles

        role_field = user_source.role_field
        field_type = field_type_registry.get_by_model(role_field.specific_class).type
        if field_type == "single_select":
            return sorted(
                {option.value for option in role_field.specific.select_options.all()}
            )

        model = self.get_user_model(user_source)
        values = (
            model.objects.exclude(
                **{f"{self._field_name(user_source.role_field_id)}__isnull": True}
            )
            .values_list(self._field_name(user_source.role_field_id), flat=True)
            .distinct()
        )
        return sorted(
            {str(value).strip() for value in values if value is not None} - {""}
        )

    def create_user(
        self,
        user_source: LocalBaserowUserSource,
        email: str,
        name: str,
        role: Optional[str] = None,
    ) -> UserSourceUser:
        subject = self._get_reader(user_source)
        if subject is None:
            raise UserSourceImproperlyConfigured("Error while creating the user")

        values = {self._field_name(user_source.email_field_id): email}
        name_type = field_type_registry.get_by_model(
            user_source.name_field.specific_class
        ).type
        if name_type in WRITABLE_NAME_FIELD_TYPES:
            values[self._field_name(user_source.name_field_id)] = name
        if role and user_source.role_field_id:
            values[self._field_name(user_source.role_field_id)] = role

        try:
            model = self.get_user_model(user_source)
            rows = action_type_registry.get_by_type(CreateRowsActionType).do(
                subject, user_source.table, [values]
            )
            row = model.objects.get(id=rows[0].id)
        except Exception as exc:
            logger.warning("Could not create the user: {!r}", exc)
            raise UserSourceImproperlyConfigured(
                "Error while creating the user"
            ) from exc

        return self._build_user(user_source, row)

    def authenticate(
        self, user_source: LocalBaserowUserSource, **kwargs
    ) -> UserSourceUser:
        if not self.is_configured(user_source):
            raise UserSourceImproperlyConfigured("The user source is not configured.")

        provider = self.get_password_provider(user_source)
        if provider is None or not provider.enabled or not provider.is_configured:
            raise UserSourceImproperlyConfigured(
                "The password authentication is not configured."
            )

        return provider.get_type().authenticate(
            provider, kwargs.get("email", ""), kwargs.get("password", "")
        )

    # -- User count ------------------------------------------------------------

    def _count_cache_key(self, user_source: LocalBaserowUserSource) -> str:
        return f"local_baserow_user_source_{user_source.id}_user_count"

    def _store_count(self, user_source: LocalBaserowUserSource, count: int):
        now = datetime.now(tz=timezone.utc)
        cache.set(
            self._count_cache_key(user_source),
            f"{count}-{now.timestamp()}",
            timeout=settings.BASEROW_ENTERPRISE_USER_SOURCE_COUNTING_CACHE_TTL_SECONDS,
        )
        return UserSourceCount(count, now)

    def update_user_count(
        self, user_sources: Optional[QuerySet[LocalBaserowUserSource]] = None
    ) -> Optional[UserSourceCount]:
        if user_sources is None:
            from baserow.core.user_sources.handler import UserSourceHandler

            user_sources = UserSourceHandler().get_user_sources(
                base_queryset=self.model_class.objects.all(), specific=True
            )

        result = None
        for user_source in user_sources:
            if not self.is_configured(user_source):
                continue
            count = user_source.table.get_model(field_ids=[]).objects.count()
            result = self._store_count(user_source, count)
        return result

    def get_user_count(
        self,
        user_source: LocalBaserowUserSource,
        force_recount: bool = False,
        update_if_uncached: bool = True,
    ) -> UserSourceCount:
        cached = (
            None if force_recount else cache.get(self._count_cache_key(user_source))
        )
        if cached:
            try:
                count, timestamp = str(cached).split("-", 1)
                return UserSourceCount(
                    int(count),
                    datetime.fromtimestamp(float(timestamp), tz=timezone.utc),
                )
            except ValueError:
                pass

        if force_recount or update_if_uncached:
            if not self.is_configured(user_source):
                return UserSourceCount(None, None)
            count = user_source.table.get_model(field_ids=[]).objects.count()
            return self._store_count(user_source, count)

        return UserSourceCount(None, None)
