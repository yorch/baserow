"""
Database API token tools shared by the clients that act for a user. The secret key of
a token is never returned: a token's key is shown, and can be rotated, in the Baserow
web app, so it doesn't pass through a chat. Tools only list and change the tokens of
the calling user in the context's workspace, like the REST endpoints.
"""

from typing import Annotated, Any

from django.db import transaction

from pydantic import Field

from baserow.contrib.database.api.tokens.serializers import TokenPermissionsField
from baserow.contrib.database.models import Database
from baserow.contrib.database.table.models import Table
from baserow.contrib.database.tokens.actions import (
    CreateDbTokenActionType,
    DeleteDbTokenActionType,
    UpdateDbTokenNameActionType,
    UpdateDbTokenPermissionsActionType,
)
from baserow.contrib.database.tokens.exceptions import TokenDoesNotExist
from baserow.contrib.database.tokens.handler import TokenHandler
from baserow.contrib.database.tokens.models import Token
from baserow.core.action.registries import action_type_registry
from baserow.core.tools import ToolContext, tool_execution
from baserow.core.tools.errors import ToolInputError
from baserow.core.tools.management import plain, translate_errors

TokenId = Annotated[int, Field(ge=1, description="The id of the token.")]
TokenName = Annotated[str, Field(min_length=1, max_length=100)]
# `true` for every table of the workspace, `false` for none, or the databases and
# tables as ["database", id] / ["table", id] pairs.
TokenPermission = Annotated[
    bool | list[tuple[str, int]] | None,
    Field(
        description=(
            "true for all tables of the workspace, false for none, or a list of "
            '["database", id] or ["table", id] pairs. Null leaves it unchanged.'
        )
    ),
]
TOKEN_ERRORS = {TokenDoesNotExist: "The token doesn't exist."}


def _serialize_token(token: Token) -> dict[str, Any]:
    return {
        "id": token.id,
        "name": token.name,
        "key_hint": f"…{token.key[-4:]}",
        "permissions": TokenPermissionsField().to_representation(token),
    }


def _get_token(ctx: ToolContext, token_id: int, lock: bool = False) -> Token:
    queryset = Token.objects.filter(workspace=ctx.workspace)
    if lock:
        queryset = queryset.select_for_update(of=("self",))
    return TokenHandler().get_token(ctx.user, token_id, base_queryset=queryset)


def _resolve_permission(ctx: ToolContext, value: Any) -> Any:
    """Turns ["table", 1] pairs into the instances of the workspace."""

    if not isinstance(value, list):
        return value
    resolved = []
    for kind, instance_id in value:
        if kind == "database":
            instance = Database.objects.filter(
                id=instance_id, workspace=ctx.workspace
            ).first()
        elif kind == "table":
            instance = Table.objects.filter(
                id=instance_id, database__workspace=ctx.workspace
            ).first()
        else:
            raise ToolInputError("The type of a permission must be database or table.")
        if instance is None:
            raise ToolInputError(f"The {kind} {instance_id} doesn't exist.")
        resolved.append(instance)
    return resolved


@tool_execution
def list_api_tokens(ctx: ToolContext) -> list[dict[str, Any]]:
    """
    List your database API tokens in this workspace with their permissions. The
    secret keys are never returned; copy them in the Baserow web app.
    """

    tokens = Token.objects.filter(user=ctx.user, workspace=ctx.workspace).order_by("id")
    return plain([_serialize_token(token) for token in tokens])


@tool_execution
def create_api_token(ctx: ToolContext, name: TokenName) -> dict[str, Any]:
    """
    Create a database API token with access to every table of the workspace. The
    secret key is not returned: copy it in the Baserow web app.
    """

    with transaction.atomic():
        token = action_type_registry.get_by_type(CreateDbTokenActionType).do(
            ctx.user, ctx.workspace, name
        )
    return plain(_serialize_token(token))


@tool_execution
def update_api_token(
    ctx: ToolContext,
    token_id: TokenId,
    name: TokenName | None = None,
    create: TokenPermission = None,
    read: TokenPermission = None,
    update: TokenPermission = None,
    delete: TokenPermission = None,
) -> dict[str, Any]:
    """Rename a database API token or change which tables it can create, read, update and delete rows in."""

    permissions = {
        key: _resolve_permission(ctx, value)
        for key, value in {
            "create": create,
            "read": read,
            "update": update,
            "delete": delete,
        }.items()
        if value is not None
    }
    with translate_errors(TOKEN_ERRORS):
        with transaction.atomic():
            token = _get_token(ctx, token_id, lock=True)
            if name is not None:
                token = action_type_registry.get_by_type(
                    UpdateDbTokenNameActionType
                ).do(ctx.user, token, name)
            if permissions:
                action_type_registry.get_by_type(UpdateDbTokenPermissionsActionType).do(
                    ctx.user, token, **permissions
                )
    return plain(_serialize_token(_get_token(ctx, token_id)))


@tool_execution
def delete_api_token(ctx: ToolContext, token_id: TokenId) -> dict[str, Any]:
    """Permanently delete a database API token. Anything using it stops working."""

    with translate_errors(TOKEN_ERRORS):
        with transaction.atomic():
            token = _get_token(ctx, token_id, lock=True)
            action_type_registry.get_by_type(DeleteDbTokenActionType).do(
                ctx.user, token
            )
    return {"deleted": True, "token_id": token_id}
