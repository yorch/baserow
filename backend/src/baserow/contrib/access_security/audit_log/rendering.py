"""
Turns the stored snapshot of an action into the text shown to people. The texts are
translated when they are rendered, so each reader sees them in their own language.
"""

from django.utils.translation import gettext as _

from baserow.core.action.registries import action_type_registry
from baserow.core.exceptions import InstanceTypeDoesNotExist

from .constants import COMMAND_REDO, COMMAND_UNDO

# Existing descriptions still mention the old name of the workspaces.
_PARAM_ALIASES = {
    "workspace_id": "group_id",
    "workspace_name": "group_name",
    "original_workspace_name": "original_group_name",
}


class _Params(dict):
    """Leaves the placeholders of missing parameters as they are."""

    def __missing__(self, key):
        return f"%({key})s"


def _fill(text: str, params: dict) -> str:
    values = _Params(params or {})
    for source, alias in _PARAM_ALIASES.items():
        if source in values:
            values.setdefault(alias, values[source])
    try:
        return _(text) % values
    except (ValueError, TypeError, KeyError):
        return _(text)


def message_id(text) -> str:
    """
    :param text: A plain or lazy translated string.
    :return: The untranslated text, which is what gets stored.
    """

    args = getattr(text, "_proxy____args", None)
    return str(args[0]) if args else str(text)


def get_registered_action_type(entry):
    try:
        return action_type_registry.get(entry.action_type)
    except InstanceTypeDoesNotExist:
        return None


def render_type(entry) -> str:
    """The short description of the action type in the active language."""

    action_type = get_registered_action_type(entry)
    if action_type is not None:
        return action_type.get_short_description()
    if entry.original_action_short_descr:
        return _(entry.original_action_short_descr)
    return _(entry.action_type.replace("_", " ").capitalize())


def render_description(entry) -> str:
    """The long description with the parameters of the action filled in."""

    params = entry.action_params or {}
    if entry.original_action_long_descr:
        text = _fill(entry.original_action_long_descr, params)
        if entry.original_action_context_descr:
            text += " " + _fill(entry.original_action_context_descr, params)
    else:
        text = render_type(entry)
    if entry.action_command_type == COMMAND_UNDO:
        return _("UNDONE: ") + text
    if entry.action_command_type == COMMAND_REDO:
        return _("REDONE: ") + text
    return text
