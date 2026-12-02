from rest_framework import serializers

from baserow.contrib.builder_extras.models import (
    BuilderCustomCode,
    BuilderCustomScript,
    CoreCodeServiceInjection,
)
from baserow.core.formula.serializers import FormulaSerializerField


class CoreCodeServiceInjectionSerializer(serializers.ModelSerializer):
    name = serializers.CharField(max_length=255)
    formula = FormulaSerializerField(required=False)

    class Meta:
        model = CoreCodeServiceInjection
        fields = ("name", "formula")


class BuilderCustomScriptSerializer(serializers.ModelSerializer):
    class Meta:
        model = BuilderCustomScript
        fields = ("id", "type", "url", "load_type", "crossorigin")
        extra_kwargs = {
            "id": {"read_only": True},
            "load_type": {"required": False},
            "crossorigin": {"required": False},
        }


class BuilderCustomCodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = BuilderCustomCode
        fields = ("css", "js")
        extra_kwargs = {"css": {"required": False}, "js": {"required": False}}


class HeadHTMLField(serializers.CharField):
    """
    Reads the custom head HTML from the custom code related to the builder. The HTML is
    never trimmed.
    """

    def __init__(self, **kwargs):
        kwargs.setdefault("required", False)
        kwargs.setdefault("allow_blank", True)
        kwargs["trim_whitespace"] = False
        super().__init__(**kwargs)

    def get_attribute(self, instance):
        if isinstance(instance, dict):
            return instance.get("head_html", "")
        return instance.custom_code.html


class HasHeadHTMLField(serializers.BooleanField):
    def __init__(self, **kwargs):
        kwargs["read_only"] = True
        super().__init__(**kwargs)

    def get_attribute(self, instance):
        return bool(instance.custom_code.html) and not instance.untrusted_content


class PublicScriptsListSerializer(serializers.ListSerializer):
    """Never exposes the scripts of an application whose content is untrusted."""

    def get_attribute(self, instance):
        if instance.untrusted_content:
            return []
        return super().get_attribute(instance)


class PublicBuilderCustomScriptSerializer(BuilderCustomScriptSerializer):
    class Meta(BuilderCustomScriptSerializer.Meta):
        list_serializer_class = PublicScriptsListSerializer
        ref_name = "PublicBuilderCustomScript"


class PublicBuilderCustomCodeSerializer(BuilderCustomCodeSerializer):
    """Never exposes the custom code of an application whose content is untrusted."""

    def get_attribute(self, instance):
        custom_code = super().get_attribute(instance)
        if instance.untrusted_content:
            return BuilderCustomCode(css="", js="")
        return custom_code

    class Meta(BuilderCustomCodeSerializer.Meta):
        ref_name = "PublicBuilderCustomCode"
