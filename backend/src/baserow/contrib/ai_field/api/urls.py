from django.urls import re_path

from .views import GenerateAIFieldValuesView, GenerateAIFormulaView

app_name = "baserow.contrib.ai_field.api"

urlpatterns = [
    re_path(
        r"(?P<field_id>[0-9]+)/generate-ai-field-values/$",
        GenerateAIFieldValuesView.as_view(),
        name="async_generate_ai_field_values",
    ),
    re_path(
        r"table/(?P<table_id>[0-9]+)/generate-ai-formula/$",
        GenerateAIFormulaView.as_view(),
        name="generate_ai_formula",
    ),
]
