from django.apps import AppConfig


class DateDependencyConfig(AppConfig):
    name = "baserow.contrib.date_dependency"
    label = "date_dependency"

    def ready(self):
        from baserow.contrib.database.field_rules.registries import (
            field_rules_type_registry,
        )

        from .field_rule_types import DateDependencyFieldRuleType

        field_rules_type_registry.register(DateDependencyFieldRuleType())
