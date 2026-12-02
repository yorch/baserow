from django.utils.functional import lazy

from rest_framework import serializers

from baserow.contrib.database.views.models import FILTER_TYPE_AND, FILTER_TYPES
from baserow.contrib.database.views.registries import view_filter_type_registry


class SelectColorValueProviderConfSerializer(serializers.Serializer):
    field_id = serializers.IntegerField(
        allow_null=True,
        required=False,
        default=None,
        help_text="The id of the single select field that gives the color of the rows.",
    )


class ConditionalColorFilterSerializer(serializers.Serializer):
    id = serializers.CharField(help_text="The unique id of the filter.")
    field = serializers.IntegerField(
        allow_null=True, help_text="The id of the field the filter applies to."
    )
    type = serializers.ChoiceField(
        choices=lazy(view_filter_type_registry.get_types, list)(),
        allow_null=True,
        help_text="The type of the filter.",
    )
    value = serializers.CharField(
        allow_blank=True,
        allow_null=True,
        default="",
        help_text="The value the filter compares with.",
    )
    group = serializers.CharField(
        allow_null=True,
        required=False,
        default=None,
        help_text="The id of the filter group the filter is part of, if any.",
    )

    def validate_value(self, value):
        return "" if value is None else value


class ConditionalColorFilterGroupSerializer(serializers.Serializer):
    id = serializers.CharField(help_text="The unique id of the filter group.")
    filter_type = serializers.ChoiceField(
        choices=FILTER_TYPES,
        default=FILTER_TYPE_AND,
        help_text="Whether all the filters of the group must match, or only one.",
    )
    parent_group = serializers.CharField(
        allow_null=True,
        required=False,
        default=None,
        help_text="The id of the filter group this group is nested in, if any.",
    )


class ConditionalColorColorSerializer(serializers.Serializer):
    id = serializers.CharField(help_text="The unique id of the color.")
    color = serializers.CharField(help_text="The name of the color.")
    operator = serializers.ChoiceField(
        choices=FILTER_TYPES,
        default=FILTER_TYPE_AND,
        help_text="Whether all the filters must match, or only one.",
    )
    filters = ConditionalColorFilterSerializer(many=True)
    filter_groups = ConditionalColorFilterGroupSerializer(
        many=True, required=False, default=list
    )

    def validate(self, data):
        group_ids = set()
        for group in data.get("filter_groups", []):
            parent_group = group.get("parent_group")
            # A group can only be nested in a group that is defined before it.
            if parent_group is not None and parent_group not in group_ids:
                raise serializers.ValidationError(
                    "Filter group references a non-existent parent group."
                )
            group_ids.add(group["id"])

        for view_filter in data.get("filters", []):
            group = view_filter.get("group")
            if group is not None and group not in group_ids:
                raise serializers.ValidationError(
                    "Filter references a non-existent group."
                )

        return data


class ConditionalColorValueProviderConfColorsSerializer(serializers.Serializer):
    colors = ConditionalColorColorSerializer(many=True)
