from typing import Any

from baserow.contrib.agent.action_tools.action_types import (
    LocalBaserowAgentActionType,
    bound_input,
)
from baserow.contrib.agent.action_tools.registries import AgentActionDefaults
from baserow.core.formula.types import BaserowFormulaObject
from baserow.core.services.models import Service

from .service_types import LocalBaserowSemanticSearchServiceType


class LocalBaserowSemanticSearchAgentActionType(LocalBaserowAgentActionType):
    """Offers the semantic search of a table as a tool of an Agent."""

    type = LocalBaserowSemanticSearchServiceType.type
    changes_data = False

    def get_defaults(self) -> AgentActionDefaults:
        query, formula = bound_input(
            "query", "string", "What to look for, in natural language."
        )
        return {
            "name": "semantic_search",
            "description": "Search the table for the rows that match the meaning of "
            "what you look for, also when they use other words. Phrase the query in "
            "natural language, as a short description of what you look for, rather "
            "than as keywords.",
            "inputs": [query],
            "service": {"search_query": formula},
        }

    def get_preview_values(
        self, service: Service, resolved_values: dict[str, Any]
    ) -> dict[str, Any]:
        """
        :return: The table, what is searched for and the most rows that are returned.
        """

        return {
            "table": service.table.name if service.table_id else None,
            "search_query": resolved_values.get("search_query"),
            "max_results": service.max_results,
        }

    def _get_late_formulas(self, service: Service):
        # The search query is resolved with the other formulas of the service, but it
        # must only read the inputs of the action like a filter.
        formulas = super()._get_late_formulas(service)
        formula = BaserowFormulaObject.to_formula(service.search_query)
        if formula["formula"]:
            formulas["search_query"] = [formula]
        return formulas
