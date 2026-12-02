"""
Tools for the authentication providers of the instance, shared by the staff-scoped MCP
server. They run the same handler as the admin REST endpoints. The secrets of a
provider are never returned.
"""

from typing import Annotated, Any

from django.db import transaction

from pydantic import Field

from baserow.api.auth_provider.serializers import AuthProviderSerializer
from baserow.api.utils import validate_data_custom_fields
from baserow.core.auth_provider.handler import AuthProviderHandler
from baserow.core.auth_provider.models import AuthProviderModel
from baserow.core.registries import auth_provider_type_registry
from baserow.core.tools import ToolContext
from baserow.core.tools.admin import admin_tool_execution
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.management import plain

from .api.admin.serializers import (
    CreateAuthProviderSerializer,
    UpdateAuthProviderSerializer,
)

# Fields of the providers that hold a secret, of which only a hint is shown.
SECRET_FIELDS = ("secret", "client_secret")
ProviderId = Annotated[int, Field(ge=1, description="The id of the provider.")]
ProviderValues = Annotated[
    dict[str, Any],
    Field(
        description="The settings of the provider type, like client_id and secret for "
        "an OAuth2 provider, base_url for GitLab, or the metadata for SAML. See "
        "admin_list_auth_providers for the types and their fields."
    ),
]


def _mask(value: Any) -> Any:
    if not value or not isinstance(value, str):
        return value
    return f"…{value[-4:]}" if len(value) > 8 else "…"


def _serialize(provider: AuthProviderModel) -> dict[str, Any]:
    provider = provider.specific
    data = plain(
        provider.get_type().get_serializer(provider, AuthProviderSerializer).data
    )
    for name in SECRET_FIELDS:
        if name in data:
            data[name] = _mask(data[name])
    return data


@admin_tool_execution
def admin_list_auth_providers(ctx: ToolContext) -> dict[str, Any]:
    """
    List the authentication provider types of the instance, with the providers that
    are configured for each, like SAML, OpenID Connect, Google, GitHub, Facebook and
    GitLab. Secrets are shown as a hint of their last characters only.
    """

    types = []
    for provider_type in auth_provider_type_registry.get_all():
        types.append(
            {
                "type": provider_type.type,
                "can_create": provider_type.can_create_new_providers(),
                "can_delete": provider_type.can_delete_existing_providers(),
                "fields": list(
                    getattr(provider_type, "request_serializer_field_names", None)
                    or getattr(provider_type, "allowed_fields", [])
                ),
                "providers": [
                    _serialize(provider) for provider in provider_type.list_providers()
                ],
            }
        )
    return {"auth_provider_types": types}


@admin_tool_execution
def admin_create_auth_provider(
    ctx: ToolContext,
    type: Annotated[
        str, Field(description="The provider type from admin_list_auth_providers.")
    ],
    values: ProviderValues,
    enabled: bool | None = None,
    domain: Annotated[
        str | None,
        Field(description="Only people with this email domain use the provider."),
    ] = None,
) -> dict[str, Any]:
    """
    Create an authentication provider, so people can sign in to the instance with it.
    """

    if type not in auth_provider_type_registry.get_types():
        raise ToolInputError(f"'{type}' is not a valid authentication provider type.")
    payload = {"type": type, **values}
    if enabled is not None:
        payload["enabled"] = enabled
    if domain is not None:
        payload["domain"] = domain
    data = validate_data_custom_fields(
        type,
        auth_provider_type_registry,
        payload,
        base_serializer_class=CreateAuthProviderSerializer,
        return_validated=True,
    )
    data.pop("type", None)
    provider_type = auth_provider_type_registry.get(type)
    with transaction.atomic(), provider_type.map_api_exceptions():
        provider = AuthProviderHandler.create_auth_provider(
            ctx.user, provider_type, **data
        )
    return _serialize(provider)


@admin_tool_execution
def admin_update_auth_provider(
    ctx: ToolContext,
    provider_id: ProviderId,
    values: Annotated[
        dict[str, Any] | None,
        Field(description="The settings of the provider type to change."),
    ] = None,
    enabled: bool | None = None,
    domain: Annotated[str | None, Field(description="The new email domain.")] = None,
) -> dict[str, Any]:
    """
    Change an authentication provider. Only the given settings change. The last
    enabled provider can't be disabled.
    """

    payload = dict(values or {})
    if enabled is not None:
        payload["enabled"] = enabled
    if domain is not None:
        payload["domain"] = domain
    if not payload:
        raise ToolInputError("Give at least one value to change.")
    provider = AuthProviderHandler.get_auth_provider_by_id(provider_id)
    provider_type = provider.get_type()
    data = validate_data_custom_fields(
        provider_type.type,
        auth_provider_type_registry,
        payload,
        base_serializer_class=UpdateAuthProviderSerializer,
        partial=True,
        return_validated=True,
    )
    with transaction.atomic(), provider_type.map_api_exceptions():
        provider = AuthProviderHandler.update_auth_provider(ctx.user, provider, **data)
    return _serialize(provider)


@admin_tool_execution
def admin_delete_auth_provider(
    ctx: ToolContext, provider_id: ProviderId
) -> dict[str, Any]:
    """
    Delete an authentication provider. People who signed in with it can no longer
    use it. The password provider can't be deleted.
    """

    provider = AuthProviderHandler.get_auth_provider_by_id(provider_id)
    with transaction.atomic():
        AuthProviderHandler.delete_auth_provider(ctx.user, provider)
    return {"deleted": True, "provider_id": provider_id}
