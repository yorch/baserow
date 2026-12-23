import json
import mimetypes
from typing import Any, Optional, Tuple

from django.db import transaction
from django.db.models import Subquery

from pydantic import BaseModel, create_model
from pydantic import Field as PydanticField

from baserow.contrib.database.fields.registries import field_type_registry
from baserow.contrib.database.rows.handler import RowHandler
from baserow.contrib.database.rows.runtime_formula_contexts import (
    HumanReadableRowContext,
)
from baserow.contrib.database.table.models import Table
from baserow.contrib.database.views.handler import ViewHandler
from baserow.core.ai_provider.resolution import ScopedAIProviderState
from baserow.core.db import specific_iterator
from baserow.core.formula import resolve_formula
from baserow.core.formula.registries import formula_runtime_function_registry
from baserow.core.generative_ai.ai_file import AIFile
from baserow.core.generative_ai.exceptions import ModelDoesNotBelongToType
from baserow.core.generative_ai.registries import (
    GenerativeAIModelType,
    generative_ai_model_type_registry,
)
from baserow.core.generative_ai.usage import ai_usage_context
from baserow.core.registries import ImportExportConfig

from .constants import (
    AI_FIELD_PROVIDER_FEATURE,
    AI_FIELD_USAGE_FEATURE,
    AI_FORMULA_USAGE_FEATURE,
)
from .exceptions import AIFieldEmptyPromptError, AIFieldReadOnlyError
from .models import AIField
from .prompts import build_formula_prompt
from .registries import ai_field_output_registry

UNUSABLE_FILES_NOTE = (
    "\n\nNote: the following files were provided but could not be included due to "
    "format, size, or processing limitations: {names}"
)


class AIFieldHandler:
    @classmethod
    def get_supported_generative_model(
        cls,
        workspace,
        ai_type: str,
        ai_model: str,
        state: Optional[ScopedAIProviderState] = None,
    ) -> GenerativeAIModelType:
        """
        :param workspace: The workspace the model is used in.
        :param ai_type: The provider type.
        :param ai_model: The model identifier.
        :param state: An already loaded state of the AI providers of the workspace.
        :raises GenerativeAITypeDoesNotExist: When the provider type isn't registered.
        :raises ModelDoesNotBelongToType: When the model isn't enabled for AI fields.
        :return: The model type of the provider.
        """

        model_type = generative_ai_model_type_registry.get(ai_type)
        enabled_models = model_type.get_enabled_models_for_feature(
            AI_FIELD_PROVIDER_FEATURE, workspace, state=state
        )
        if ai_model not in enabled_models:
            raise ModelDoesNotBelongToType(model_name=ai_model)
        return model_type

    @classmethod
    def _get_files(cls, ai_field: AIField, row) -> list[AIFile]:
        file_field = ai_field.ai_file_field
        if file_field is None:
            return []

        files = []
        for user_file in getattr(row, file_field.db_column, None) or []:
            name = user_file.get("name")
            if not name:
                continue
            mime_type = (
                user_file.get("mime_type")
                or mimetypes.guess_type(name)[0]
                or "application/octet-stream"
            )
            files.append(
                AIFile(
                    name=name,
                    original_name=user_file.get("visible_name") or name,
                    size=user_file.get("size") or 0,
                    mime_type=mime_type,
                )
            )
        return files

    @classmethod
    def generate_value_with_ai(
        cls,
        ai_field: AIField,
        row,
        state: Optional[ScopedAIProviderState] = None,
        usage_reference: Optional[Tuple[str, Any]] = None,
    ):
        """
        Asks the model of the field for the value of the row.

        :param ai_field: The AI field to generate the value for.
        :param row: The row, a model instance that has all the fields.
        :param state: An already loaded state of the AI providers of the workspace.
        :param usage_reference: The type and id of what the AI usage is attributed to.
        :raises AIFieldEmptyPromptError: When the prompt of the row resolves to an
            empty text.
        :return: The value that can be stored in the cell: a text, or a select option
            or None for a choice.
        """

        workspace = ai_field.table.database.workspace
        model_type = cls.get_supported_generative_model(
            workspace,
            ai_field.ai_generative_ai_type,
            ai_field.ai_generative_ai_model,
            state,
        )
        output_type = ai_field_output_registry.get(ai_field.ai_output_type)

        prompt = str(
            resolve_formula(
                ai_field.ai_prompt,
                formula_runtime_function_registry,
                HumanReadableRowContext(row, exclude_field_ids=[ai_field.id]),
            )
        )
        if not prompt.strip():
            raise AIFieldEmptyPromptError()

        instructions = output_type.get_prompt_instructions(ai_field)
        if instructions:
            prompt = f"{prompt}\n\n{instructions}"

        kwargs = {}
        choices = output_type.get_choices(ai_field)
        if choices is not None:
            kwargs["output_type"] = choices

        resolved = model_type.resolve_model_settings(
            ai_field.ai_generative_ai_model, workspace, state=state
        )
        settings_override = resolved.settings
        if settings_override is not None:
            kwargs["settings_override"] = settings_override

        files = []
        if model_type.supports_files and ai_field.ai_file_field_id:
            files = cls._get_files(ai_field, row)

        reference_type, reference_id = usage_reference or (None, None)
        try:
            if files:
                accepted = model_type.prepare_files(files, workspace, settings_override)
                content = [f.content for f in accepted if f.content is not None]
                if content:
                    kwargs["content"] = content
                skipped = [f.original_name for f in files if f.content is None]
                if skipped:
                    prompt += UNUSABLE_FILES_NOTE.format(names=", ".join(skipped))

            with ai_usage_context(
                feature=AI_FIELD_USAGE_FEATURE,
                uses_shared_key=resolved.uses_shared_key,
                reference_type=reference_type,
                reference_id=reference_id,
            ):
                value = model_type.prompt(
                    ai_field.ai_generative_ai_model,
                    prompt,
                    workspace=workspace,
                    temperature=ai_field.ai_temperature,
                    **kwargs,
                )
        finally:
            if files:
                model_type.cleanup_files(files, workspace, settings_override)

        if choices is not None:
            value = output_type.resolve_choice(value, ai_field)
        return value

    @classmethod
    def update_generated_value(
        cls,
        user,
        ai_field: AIField,
        row_id: int,
        value: Any,
        model,
        view=None,
    ) -> bool:
        """
        Stores a generated value, unless the field doesn't accept it anymore.

        :param user: The user on whose behalf the row is updated.
        :param ai_field: The field the value was generated for.
        :param row_id: The id of the row to store the value in.
        :param value: The generated value.
        :param model: The table model.
        :param view: The view that scopes the write, when generation was started from one.
        :raises RowDoesNotExist: When the row doesn't exist anymore.
        :raises AIFieldReadOnlyError: When the field is marked read-only.
        :return: False when the field was deleted or changed in a way that makes the
            value invalid while generating, the value is then discarded.
        """

        table = ai_field.table
        # Load the current settings only if the field still exists with the same
        # output type.
        stored_field = AIField.objects.filter(
            id=ai_field.id,
            ai_output_type=ai_field.ai_output_type,
            trashed=False,
        )
        current_rich_text = Subquery(
            stored_field.values("long_text_enable_rich_text")[:1]
        )
        current_read_only = Subquery(stored_field.values("read_only")[:1])
        if view is not None:
            view = ViewHandler().get_view_as_user(user, view.id, table_id=table.id)
        row_handler = RowHandler()
        with transaction.atomic():
            row = row_handler.get_row_for_update(
                user,
                table,
                row_id,
                model=model,
                base_queryset=model.objects.annotate(
                    _ai_field_current_rich_text=current_rich_text,
                    _ai_field_current_read_only=current_read_only,
                ),
            )
            current = getattr(row, "_ai_field_current_rich_text", None)
            if current is None:
                return False
            if getattr(row, "_ai_field_current_read_only", False):
                raise AIFieldReadOnlyError()

            current_field = AIField(
                id=ai_field.id,
                ai_output_type=ai_field.ai_output_type,
                long_text_enable_rich_text=current,
            )
            output_type = ai_field_output_registry.get(ai_field.ai_output_type)
            value = output_type.sanitize_value(current_field, value)
            row_handler.update_row(
                user,
                table,
                row,
                {ai_field.db_column: value},
                model=model,
                view=view,
                values_already_prepared=True,
            )
        return True

    @classmethod
    def generate_formula_with_ai(
        cls,
        table: Table,
        ai_type: str,
        ai_model: str,
        ai_prompt: str,
        ai_temperature: Optional[float] = None,
    ) -> str:
        """
        Asks the model for a formula that does what the prompt describes.

        :param table: The table the formula is for.
        :param ai_type: The provider type.
        :param ai_model: The model identifier.
        :param ai_prompt: The description of the formula.
        :param ai_temperature: The optional temperature of the model.
        :raises GenerativeAITypeDoesNotExist: When the provider type isn't registered.
        :raises ModelDoesNotBelongToType: When the model isn't enabled for AI fields.
        :raises GenerativeAIPromptError: When the model fails.
        :return: The generated formula.
        """

        workspace = table.database.workspace
        model_type = cls.get_supported_generative_model(workspace, ai_type, ai_model)

        # The fields leave the instance in the prompt, so nothing sensitive, like the
        # keys of a button field, can be part of them.
        config = ImportExportConfig(
            include_permission_data=False, exclude_sensitive_data=True
        )
        schema = []
        for field in specific_iterator(table.field_set.all()):
            field_type = field_type_registry.get_by_model(field)
            schema.append(
                field_type.export_serialized(field, import_export_config=config)
            )
        message = build_formula_prompt(
            json.dumps(schema, indent=4, default=str), ai_prompt
        )

        output = _get_formula_output_model()
        with ai_usage_context(feature=AI_FORMULA_USAGE_FEATURE):
            result = model_type.prompt(
                ai_model,
                message,
                output_type=output,
                workspace=workspace,
                temperature=ai_temperature,
            )
        return result.formula


def _get_formula_output_model() -> type[BaseModel]:
    return create_model(
        "GeneratedFormula",
        formula=(str, PydanticField(description="The generated Baserow formula")),
    )
