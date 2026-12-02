from django.apps import AppConfig


class ViewFeaturesConfig(AppConfig):
    name = "baserow.contrib.view_features"
    label = "view_features"

    def ready(self):
        from baserow.contrib.database.views.registries import (
            decorator_type_registry,
            decorator_value_provider_type_registry,
            form_view_mode_registry,
            view_ownership_type_registry,
        )
        from baserow.core.registries import permission_manager_type_registry

        from .decorator_types import (
            BackgroundColorDecoratorType,
            LeftBorderColorDecoratorType,
        )
        from .decorator_value_provider_types import (
            ConditionalColorValueProviderType,
            SingleSelectColorValueProviderType,
        )
        from .form_view_mode_types import FormViewModeTypeSurvey
        from .permission_manager import ViewOwnershipPermissionManagerType
        from .view_ownership_types import PersonalViewOwnershipType

        view_ownership_type_registry.register(PersonalViewOwnershipType())
        permission_manager_type_registry.register(ViewOwnershipPermissionManagerType())

        form_view_mode_registry.register(FormViewModeTypeSurvey())

        decorator_type_registry.register(LeftBorderColorDecoratorType())
        decorator_type_registry.register(BackgroundColorDecoratorType())
        decorator_value_provider_type_registry.register(
            SingleSelectColorValueProviderType()
        )
        decorator_value_provider_type_registry.register(
            ConditionalColorValueProviderType()
        )

        # Imported for its side effect: connecting the signal receivers.
        from . import receivers  # noqa: F401
