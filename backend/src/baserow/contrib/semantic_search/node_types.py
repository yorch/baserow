from django.utils.translation import gettext_lazy as _

from baserow.contrib.automation.nodes.node_types import (
    AutomationActionNodeType,
    LocalBaserowTableNodeTypeMixin,
)

from .models import LocalBaserowSemanticSearchActionNode
from .service_types import LocalBaserowSemanticSearchServiceType


class LocalBaserowSemanticSearchActionNodeType(
    LocalBaserowTableNodeTypeMixin, AutomationActionNodeType
):
    """An automation action that finds the rows that match the meaning of a text."""

    display_name = _("Semantic search")
    type = "local_baserow_semantic_search"
    model_class = LocalBaserowSemanticSearchActionNode
    service_type = LocalBaserowSemanticSearchServiceType.type
