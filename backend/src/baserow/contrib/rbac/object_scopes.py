from django.db.models import Q, QuerySet

from baserow.core.registries import ObjectScopeType, object_scope_type_registry

from .models import Team, TeamSubject

# For every scope type owned by this app: the type that sits directly above it, the
# relation path to follow from its rows to the owning workspace, and the lookups used
# to find its rows from each scope type that may sit above it. Both the queryset
# enhancement and the filter building are derived from this single table.
_SCOPE_LAYOUT = {
    "team": {
        "parent": "workspace",
        "joins": ("workspace",),
        "lookups": {"workspace": "workspace"},
    },
    "team_subject": {
        "parent": "team",
        "joins": ("team__workspace",),
        "lookups": {"workspace": "team__workspace", "team": "team"},
    },
}


class _LayoutScopeType(ObjectScopeType):
    """
    Base class resolving parent, queryset and filters through `_SCOPE_LAYOUT`.
    """

    def _layout(self) -> dict:
        return _SCOPE_LAYOUT[self.type]

    def get_parent_scope(self):
        return object_scope_type_registry.get(self._layout()["parent"])

    def get_enhanced_queryset(self, include_trash: bool = False) -> QuerySet:
        return self.get_base_queryset(include_trash).select_related(
            *self._layout()["joins"]
        )

    def get_filter_for_scope_type(self, scope_type, scopes):
        lookup = self._layout()["lookups"].get(scope_type.type)
        if lookup is None:
            raise TypeError("The given type is not handled.")
        return Q(**{f"{lookup}__in": [scope.id for scope in scopes]})


class TeamObjectScopeType(_LayoutScopeType):
    type = "team"
    model_class = Team


class TeamSubjectObjectScopeType(_LayoutScopeType):
    type = "team_subject"
    model_class = TeamSubject
