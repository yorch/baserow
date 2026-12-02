from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from baserow.contrib.automation.nodes.models import AutomationActionNode
from baserow.contrib.builder.elements.models import Element, FormElement
from baserow.contrib.builder.workflow_actions.models import BuilderWorkflowServiceAction
from baserow.core.fields import AutoOneToOneField
from baserow.core.formula.field import FormulaField, JSONFormulaField
from baserow.core.services.models import Service

CORE_CODE_SERVICE_CODE_MAX_LENGTH = 4096


# ---------------------------------------------------------------------------
# Services
# ---------------------------------------------------------------------------


class CoreCodeService(Service):
    """A service executing user JavaScript in the code runner sandbox."""

    code = models.TextField(
        blank=True,
        max_length=CORE_CODE_SERVICE_CODE_MAX_LENGTH,
        help_text="The JavaScript code defining a `main(context)` function.",
    )


class CoreCodeServiceInjection(models.Model):
    """A named formula whose resolved value is passed to `main` in `context`."""

    service = models.ForeignKey(
        CoreCodeService, on_delete=models.CASCADE, related_name="injections"
    )
    name = models.CharField(max_length=255, help_text="The name in the context.")
    formula = FormulaField(blank=True, help_text="The value of the injection.")

    class Meta:
        ordering = ("id",)


class CoreXLSFileReaderService(Service):
    """A service reading the rows of an XLS or XLSX file."""

    file = FormulaField(blank=True, help_text="The XLS or XLSX file to read.")
    sheet_name = FormulaField(
        blank=True, help_text="The sheet to read, the first one if empty."
    )
    first_line_is_header = models.BooleanField(
        default=True,
        help_text="Whether the first row of the sheet contains column names.",
    )


# ---------------------------------------------------------------------------
# Builder workflow actions and automation nodes
# ---------------------------------------------------------------------------


class CoreCodeWorkflowAction(BuilderWorkflowServiceAction): ...


class CoreXLSFileReaderWorkflowAction(BuilderWorkflowServiceAction): ...


class CoreCodeActionNode(AutomationActionNode): ...


class CoreXLSFileReaderActionNode(AutomationActionNode): ...


# ---------------------------------------------------------------------------
# Builder elements
# ---------------------------------------------------------------------------


class HTMLElement(Element):
    html = FormulaField(help_text="The HTML to display on the page.")


class GraphSeriesChartType(models.TextChoices):
    BAR = "BAR", "Bar"
    LINE = "LINE", "Line"


class GraphElement(Element):
    labels = FormulaField(
        blank=True,
        default="",
        help_text="A formula resolving to the array of labels of the graph.",
    )
    series = JSONFormulaField(
        default=list,
        properties=["label", "values"],
        help_text="The series of the graph, each with a label and values formula.",
    )


class FileInputElement(FormElement):
    label = FormulaField(default="", help_text="The label of the input.")
    default_name = FormulaField(default="", help_text="The default file name(s).")
    default_url = FormulaField(default="", help_text="The default file url(s).")
    help_text = FormulaField(default="", help_text="The help text of the input.")
    multiple = models.BooleanField(
        default=False, help_text="Whether several files can be uploaded."
    )
    max_filesize = models.PositiveIntegerField(
        default=5,
        validators=[MinValueValidator(1), MaxValueValidator(100)],
        help_text="The maximum size of a file in MB.",
    )
    allowed_filetypes = models.JSONField(
        default=list,
        help_text="The allowed file types, extensions, MIME types or wildcards.",
    )
    preview = models.BooleanField(
        default=False, help_text="Whether to preview the selected images."
    )


# ---------------------------------------------------------------------------
# Builder custom code
# ---------------------------------------------------------------------------


class BuilderCustomCode(models.Model):
    builder = AutoOneToOneField(
        "builder.Builder", on_delete=models.CASCADE, related_name="custom_code"
    )
    css = models.TextField(blank=True, help_text="Custom CSS of the application.")
    js = models.TextField(blank=True, help_text="Custom JS of the application.")
    html = models.TextField(
        blank=True,
        default="",
        db_default="",
        help_text="Custom HTML added to the head of the published pages.",
    )


class BuilderCustomScript(models.Model):
    class TYPES(models.TextChoices):
        STYLESHEET = "stylesheet"
        JAVASCRIPT = "javascript"

    class LOAD_TYPES(models.TextChoices):
        NONE = ""
        DEFER = "defer"
        ASYNC = "async"

    class CROSSORIGIN(models.TextChoices):
        NONE = ""
        ANONYMOUS = "anonymous"
        CREDENTIALS = "credentials"

    builder = models.ForeignKey(
        "builder.Builder", on_delete=models.CASCADE, related_name="scripts"
    )
    order = models.PositiveIntegerField(default=0)
    type = models.CharField(
        max_length=16, choices=TYPES.choices, default=TYPES.JAVASCRIPT
    )
    url = models.URLField(blank=True, max_length=2000)
    load_type = models.CharField(
        max_length=8, choices=LOAD_TYPES.choices, default=LOAD_TYPES.NONE, blank=True
    )
    crossorigin = models.CharField(
        max_length=16, choices=CROSSORIGIN.choices, default=CROSSORIGIN.NONE, blank=True
    )

    class Meta:
        ordering = ("order", "id")
