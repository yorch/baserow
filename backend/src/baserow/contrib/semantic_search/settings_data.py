from django.conf import settings
from django.http import HttpRequest

from baserow.api.settings.registries import SettingsDataType
from baserow.core.embeddings import vector_search_available


class SemanticSearchSettingsDataType(SettingsDataType):
    type = "semantic_search"

    def get_settings_data(self, request: HttpRequest) -> dict:
        return {
            "available": bool(vector_search_available()),
            "max_results": settings.BASEROW_SEMANTIC_SEARCH_MAX_RESULTS,
        }
