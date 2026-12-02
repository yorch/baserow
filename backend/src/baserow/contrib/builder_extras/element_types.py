import mimetypes
import uuid
from typing import Any, Dict, Generator, List
from urllib.parse import unquote, urlparse

from django.utils.translation import gettext_lazy as _

from rest_framework import serializers
from rest_framework.exceptions import ValidationError as DRFValidationError

from baserow.contrib.builder.constants import COLOR_FIELD_MAX_LENGTH
from baserow.contrib.builder.elements.element_types import InputElementType
from baserow.contrib.builder.elements.registries import ElementType
from baserow.contrib.builder.types import ElementDict
from baserow.core.formula.field import BASEROW_FORMULA_VERSION_INITIAL
from baserow.core.formula.serializers import FormulaSerializerField
from baserow.core.formula.types import (
    BASEROW_FORMULA_FORMAT_MARKDOWN,
    BASEROW_FORMULA_FORMAT_PLAIN,
    BASEROW_FORMULA_MODE_SIMPLE,
    BaserowFormulaObject,
)
from baserow.core.import_export.untrusted_content import UntrustedContentTypeMixin
from baserow.core.registry import Instance
from baserow.core.services.dispatch_context import DispatchContext

from .models import FileInputElement, GraphElement, GraphSeriesChartType, HTMLElement


def _formula(value: str = "") -> BaserowFormulaObject:
    return BaserowFormulaObject(
        formula=value,
        mode=BASEROW_FORMULA_MODE_SIMPLE,
        version=BASEROW_FORMULA_VERSION_INITIAL,
    )


class HTMLElementType(UntrustedContentTypeMixin, ElementType):
    display_name = _("HTML")
    type = "html"
    model_class = HTMLElement
    allowed_fields = ["html"]
    serializer_field_names = ["html"]
    simple_formula_fields = ["html"]

    class SerializedDict(ElementDict):
        html: BaserowFormulaObject

    @property
    def serializer_field_overrides(self):

        return {
            "html": FormulaSerializerField(
                help_text=HTMLElement._meta.get_field("html").help_text,
            ),
        }

    def get_import_report_entry(self, instance):
        # An element without any source has nothing to be trusted.
        if not (instance.html or {}).get("formula", "").strip():
            return None
        return {
            "type": "html",
            "id": instance.id,
            "page_id": instance.page_id,
            "page_name": instance.page.name,
        }

    def get_pytest_params(self, pytest_data_fixture):
        return {"html": _formula("'<div id=\"widget\"></div>'")}


class GraphSeriesSerializer(serializers.Serializer):
    uid = serializers.UUIDField(
        format="hex_verbose", required=False, default=uuid.uuid4
    )
    label = FormulaSerializerField(help_text="A formula for the series label.")
    values = FormulaSerializerField(
        help_text="A formula resolving to the array of numbers of the series."
    )
    color = serializers.CharField(
        max_length=COLOR_FIELD_MAX_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )
    chart_type = serializers.ChoiceField(
        choices=GraphSeriesChartType.choices,
        required=False,
        default=GraphSeriesChartType.BAR,
    )

    def to_internal_value(self, data):
        # The formula serializer fields also read a missing key as an empty value.
        for key in ("label", "values"):
            if not isinstance(data, dict) or key not in data:
                raise DRFValidationError({key: ["This field is required."]})
        value = super().to_internal_value(data)
        value["uid"] = str(value["uid"])
        return value


class GraphElementType(ElementType):
    display_name = _("Graph")
    type = "graph"
    model_class = GraphElement
    allowed_fields = ["labels", "series"]
    serializer_field_names = ["labels", "series"]
    simple_formula_fields = ["labels"]

    class SerializedDict(ElementDict):
        labels: BaserowFormulaObject
        series: List[Dict[str, Any]]

    @property
    def serializer_field_overrides(self):
        from baserow.contrib.builder.api.theme.serializers import (
            DynamicConfigBlockSerializer,
        )
        from baserow.contrib.builder.theme.theme_config_block_types import (
            TypographyThemeConfigBlockType,
        )

        return {
            "labels": FormulaSerializerField(
                help_text=GraphElement._meta.get_field("labels").help_text,
                required=False,
                default="",
            ),
            "series": GraphSeriesSerializer(
                many=True,
                required=False,
                help_text=GraphElement._meta.get_field("series").help_text,
            ),
            "styles": DynamicConfigBlockSerializer(
                required=False,
                property_names=["graph"],
                theme_config_block_type_names=[[TypographyThemeConfigBlockType.type]],
                serializer_kwargs={"required": False},
            ),
        }

    def formula_generator(
        self, element: GraphElement
    ) -> Generator[str | Instance, str, None]:
        yield from super().formula_generator(element)

        for index, series in enumerate(element.series or []):
            for key in ("label", "values"):
                new_formula = yield BaserowFormulaObject.to_formula(series.get(key, ""))
                if new_formula is not None:
                    element.series[index][key] = new_formula
                    yield element

    def get_pytest_params(self, pytest_data_fixture):
        return {
            "labels": _formula("'a,b,c'"),
            "series": [
                {
                    "uid": "0123456789abcdef0123456789abcdef",
                    "label": _formula("'Series 1'"),
                    "values": _formula("'1,2,3'"),
                    "color": "",
                    "chart_type": GraphSeriesChartType.BAR.value,
                }
            ],
        }


def _normalize_filetype(entry: str) -> str:
    return entry.strip().lower()


def is_allowed_content_type(
    content_type: str, allowed_filetypes: List[str], file_name: str = ""
) -> bool:
    """
    Whether a MIME type is accepted by a list of allowed file types. An entry can be
    an extension (with or without the dot), an exact MIME type or a major wildcard
    like `image/*`. An empty list accepts everything.
    """

    if not allowed_filetypes:
        return True

    content_type = (content_type or "").split(";")[0].strip().lower()
    if content_type == "image/jpg":
        content_type = "image/jpeg"

    extensions = {ext.lower() for ext in mimetypes.guess_all_extensions(content_type)}
    if content_type == "image/jpeg":
        extensions |= {".jpg", ".jpeg"}

    for entry in allowed_filetypes:
        entry = _normalize_filetype(str(entry))
        if not entry:
            continue
        if "/" in entry:
            if entry == "image/jpg":
                entry = "image/jpeg"
            if entry.endswith("/*"):
                if content_type.startswith(entry[:-1]):
                    return True
            elif entry == content_type:
                return True
        else:
            extension = entry if entry.startswith(".") else f".{entry}"
            if extension == ".jpg":
                extension = ".jpeg" if ".jpeg" in extensions else extension
            if extension in extensions or (
                file_name and file_name.lower().endswith(extension)
            ):
                return True
    return False


class FileInputElementType(InputElementType):
    display_name = _("File input")
    type = "input_file"
    model_class = FileInputElement
    allowed_fields = [
        "label",
        "default_name",
        "default_url",
        "help_text",
        "required",
        "multiple",
        "max_filesize",
        "allowed_filetypes",
        "preview",
    ]
    serializer_field_names = allowed_fields
    simple_formula_fields = ["label", "default_name", "default_url", "help_text"]

    class SerializedDict(ElementDict):
        label: BaserowFormulaObject
        default_name: BaserowFormulaObject
        default_url: BaserowFormulaObject
        help_text: BaserowFormulaObject
        required: bool
        multiple: bool
        max_filesize: int
        allowed_filetypes: List[str]
        preview: bool

    @property
    def serializer_field_overrides(self):
        from baserow.contrib.builder.api.theme.serializers import (
            DynamicConfigBlockSerializer,
        )
        from baserow.contrib.builder.theme.theme_config_block_types import (
            InputThemeConfigBlockType,
            TypographyThemeConfigBlockType,
        )

        model = FileInputElement
        plain_and_markdown = [
            BASEROW_FORMULA_FORMAT_PLAIN,
            BASEROW_FORMULA_FORMAT_MARKDOWN,
        ]
        return {
            "label": FormulaSerializerField(
                allowed_formats=plain_and_markdown,
                help_text=model._meta.get_field("label").help_text,
            ),
            "default_name": FormulaSerializerField(
                help_text=model._meta.get_field("default_name").help_text
            ),
            "default_url": FormulaSerializerField(
                help_text=model._meta.get_field("default_url").help_text
            ),
            "help_text": FormulaSerializerField(
                allowed_formats=plain_and_markdown,
                help_text=model._meta.get_field("help_text").help_text,
            ),
            "required": serializers.BooleanField(
                help_text=model._meta.get_field("required").help_text,
                default=False,
                required=False,
            ),
            "multiple": serializers.BooleanField(
                help_text=model._meta.get_field("multiple").help_text,
                default=False,
                required=False,
            ),
            "max_filesize": serializers.IntegerField(
                help_text=model._meta.get_field("max_filesize").help_text,
                min_value=1,
                max_value=100,
                default=5,
                required=False,
            ),
            "allowed_filetypes": serializers.ListField(
                child=serializers.CharField(max_length=255),
                help_text=model._meta.get_field("allowed_filetypes").help_text,
                default=list,
                required=False,
            ),
            "preview": serializers.BooleanField(
                help_text=model._meta.get_field("preview").help_text,
                default=False,
                required=False,
            ),
            "styles": DynamicConfigBlockSerializer(
                required=False,
                property_names=["input"],
                theme_config_block_type_names=[
                    [
                        InputThemeConfigBlockType.type,
                        TypographyThemeConfigBlockType.type,
                    ]
                ],
                serializer_kwargs={"required": False},
            ),
        }

    def get_pytest_params(self, pytest_data_fixture):
        return {
            "label": _formula(),
            "default_name": _formula(),
            "default_url": _formula(),
            "help_text": _formula(),
            "required": False,
            "multiple": False,
            "max_filesize": 5,
            "allowed_filetypes": [],
            "preview": False,
        }

    def _validate_single(
        self, element: FileInputElement, value: Any, dispatch_context: DispatchContext
    ) -> Any:
        if value is None:
            return None

        if not isinstance(value, dict):
            raise TypeError("The value must be a file.")

        name = value.get("name") or ""
        display_name = name or "unnamed"

        if value.get("__file__") and value.get("file") is not None:
            request = getattr(dispatch_context, "request", None)
            files = getattr(request, "FILES", None)
            uploaded = files.get(str(value["file"])) if files is not None else None
            if uploaded is None:
                raise ValueError(f"The file {display_name} was not uploaded.")

            content_type = getattr(uploaded, "content_type", "") or ""
            if not is_allowed_content_type(
                content_type, element.allowed_filetypes or [], name
            ):
                raise TypeError(f"The file {display_name} type is not allowed.")

            if uploaded.size > element.max_filesize * 1024 * 1024:
                raise ValueError(
                    f"The file {display_name} is too large. "
                    f"Max {element.max_filesize}MB"
                )
            return {**value, "file": uploaded, "content_type": content_type}

        if value.get("url"):
            return value

        raise ValueError(f"The file {display_name} is not valid.")

    def is_valid(
        self, element: FileInputElement, value: Any, dispatch_context: DispatchContext
    ) -> Any:
        if element.multiple:
            if value is None:
                values = None
            elif isinstance(value, list):
                values = [
                    self._validate_single(element, item, dispatch_context)
                    for item in value
                ]
            else:
                raise TypeError("The value must be a list of files.")
            if element.required and not values:
                raise ValueError("The value is required")
            return values

        if element.required and not value:
            raise ValueError("The value is required")
        return self._validate_single(element, value, dispatch_context)

    def get_default_files(self, element: FileInputElement, names, urls) -> List[dict]:
        """
        Combines resolved default names and urls into file references. Names must
        match the urls in number; a missing name is derived from the last url segment.
        """

        urls = [urls] if isinstance(urls, str) else list(urls or [])
        names = [names] if isinstance(names, str) else list(names or [])
        if not any(names):
            names = []
        if names and len(names) != len(urls):
            raise ValueError("The number of default names must match the urls.")
        result = []
        for index, url in enumerate(urls):
            name = names[index] if names else ""
            if not name:
                name = unquote(urlparse(url).path.rstrip("/").split("/")[-1])
            result.append({"name": name, "url": url})
        return result
