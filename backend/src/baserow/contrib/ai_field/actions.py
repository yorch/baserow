import dataclasses
from typing import Optional

from django.contrib.auth.models import AbstractUser
from django.utils.translation import gettext_lazy as _

from baserow.contrib.database.action.scopes import (
    TABLE_ACTION_CONTEXT,
    TableActionScopeType,
)
from baserow.contrib.database.table.models import Table
from baserow.core.action.registries import (
    ActionScopeStr,
    ActionType,
    ActionTypeDescription,
)

from .handler import AIFieldHandler


class GenerateFormulaWithAIActionType(ActionType):
    """
    Generates a formula with AI. Nothing can be undone, the action is only registered
    so that it appears in the history of the table.
    """

    type = "generate_formula_with_ai"
    description = ActionTypeDescription(
        _("Generate Formula With AI"),
        _('Generate formula with AI using "%(ai_type)s" and "%(ai_model)s"'),
        TABLE_ACTION_CONTEXT,
    )

    @dataclasses.dataclass
    class Params:
        table_id: int
        table_name: str
        database_id: int
        database_name: str
        ai_type: str
        ai_model: str

    @classmethod
    def do(
        cls,
        user: AbstractUser,
        table: Table,
        ai_type: str,
        ai_model: str,
        ai_prompt: str,
        ai_temperature: Optional[float] = None,
    ) -> str:
        """
        :param user: The user that asks for the formula.
        :param table: The table the formula is for.
        :param ai_type: The provider type.
        :param ai_model: The model identifier.
        :param ai_prompt: The description of the formula.
        :param ai_temperature: The optional temperature of the model.
        :return: The generated formula.
        """

        formula = AIFieldHandler.generate_formula_with_ai(
            table, ai_type, ai_model, ai_prompt, ai_temperature
        )

        database = table.database
        params = cls.Params(
            table.id, table.name, database.id, database.name, ai_type, ai_model
        )
        cls.register_action(
            user, params, cls.scope(table.id), workspace=database.workspace
        )
        return formula

    @classmethod
    def scope(cls, table_id: int) -> ActionScopeStr:
        return TableActionScopeType.value(table_id)
