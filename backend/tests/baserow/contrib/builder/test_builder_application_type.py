import json
import uuid
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch

from django.conf import settings

import pytest
import zipstream

from baserow.contrib.builder.application_types import BuilderApplicationType
from baserow.contrib.builder.builder_beta_init_application import (
    BuilderApplicationTypeInitApplication,
)
from baserow.contrib.builder.elements.models import (
    LinkElement,
)
from baserow.contrib.builder.models import (
    Builder,
    BuilderBreakpointsValidationError,
)
from baserow.contrib.builder.pages.models import Page
from baserow.contrib.builder.theme.handler import ThemeHandler
from baserow.contrib.builder.theme.registries import theme_config_block_registry
from baserow.contrib.database.application_types import DatabaseApplicationType
from baserow.core.action.models import Action
from baserow.core.action.registries import action_type_registry
from baserow.core.actions import CreateApplicationActionType
from baserow.core.handler import CoreHandler
from baserow.core.management.commands.export_workspace_applications import (
    cli_import_export_config,
)
from baserow.core.registries import ImportExportConfig, application_type_registry
from baserow.core.storage import ExportZipFile
from baserow.core.trash.handler import TrashHandler


def test_builder_application_type_import_application_priority():
    database_type = application_type_registry.get(DatabaseApplicationType.type)
    builder_type = application_type_registry.get(BuilderApplicationType.type)
    manual_ordering = [database_type, builder_type]
    expected_ordering = sorted(
        application_type_registry.get_all(),
        key=lambda element_type: element_type.import_application_priority,
        reverse=True,
    )
    assert manual_ordering == expected_ordering[0 : len(manual_ordering)], (
        "The application types ordering are expected to be: "
        "databases first, then applications, then everything else."
    )


@pytest.mark.django_db
def test_builder_application_type_init_application(data_fixture):
    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)

    assert Page.objects_without_shared.count() == 0

    BuilderApplicationType().init_application(user, builder)

    assert Page.objects_without_shared.count() == 2  # With demo data


@pytest.mark.django_db
def test_builder_application_type_init_application_customers_table_use(data_fixture):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    database = data_fixture.create_database_application(user=user, workspace=workspace)
    builder = data_fixture.create_builder_application(user=user, workspace=workspace)

    from baserow.contrib.builder.builder_beta_init_application import (
        BuilderApplicationTypeInitApplication,
    )

    builder_init = BuilderApplicationTypeInitApplication(user, builder)

    # Correct: name, workspace. Wrong: fields (none).
    table = data_fixture.create_database_table(name="Customers", database=database)
    assert table.field_set.count() == 0
    assert builder_init.get_target_table() is None
    table.delete()

    # Correct: name, field names, workspace. Wrong: fields types.
    table = data_fixture.create_database_table(name="Customers", database=database)
    data_fixture.create_number_field(table=table, name="Name")
    data_fixture.create_number_field(table=table, name="Last name")
    assert builder_init.get_target_table() is None
    table.delete()

    # Correct: name, single field, workspace. Wrong: Last name field.
    table = data_fixture.create_database_table(name="Customers", database=database)
    data_fixture.create_text_field(table=table, name="Name")
    assert builder_init.get_target_table() is None
    table.delete()

    # Correct: nearly all. Wrong: workspace.
    table = data_fixture.create_database_table(name="Customers")
    data_fixture.create_text_field(table=table, name="Name")
    data_fixture.create_text_field(table=table, name="Last name")
    assert builder_init.get_target_table() is None
    table.delete()

    # Everything matches.
    table = data_fixture.create_database_table(name="Customers", database=database)
    data_fixture.create_text_field(table=table, name="Name")
    data_fixture.create_text_field(table=table, name="Last name")
    assert builder_init.get_target_table() == table
    table.delete()


PAGE_2_IMPORT_REFERENCE = {
    "id": 998,
    "name": "Megan Clark",
    "order": 2,
    "path": "/test2",
    "path_params": {},
    "workflow_actions": [],
    "shared": False,
    "visibility": Page.VISIBILITY_TYPES.ALL.value,
    "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
    "roles": [],
    "graph": {
        "0": 997,
        "997": {},
    },
    "elements": [
        {
            "id": 997,
            "type": "heading",
            "style_background": "none",
            "style_background_color": "#ffffffff",
            "style_border_bottom_color": "border",
            "style_border_bottom_size": 0,
            "style_border_top_color": "border",
            "style_border_top_size": 0,
            "style_width": "normal",
            "style_width_child": "normal",
            "order": 1,
            "value": "",
            "level": 1,
            "roles": [],
            "role_type": "allow_all",
        }
    ],
    "data_sources": [
        {
            "id": 1,
            "name": "source 2",
            "order": "1.00000000000000000000",
            "service": {
                "id": 1,
                "integration_id": 42,
                "row_id": "",
                "view_id": None,
                "table_id": None,
                "search_query": "",
                "filter_type": "AND",
                "type": "local_baserow_get_row",
            },
        },
        {
            "id": 3,
            "name": "source 3",
            "order": "2.00000000000000000000",
            "service": {
                "id": 2,
                "default_result_count": 20,
                "integration_id": 42,
                "view_id": None,
                "table_id": None,
                "search_query": "",
                "filter_type": "AND",
                "type": "local_baserow_list_rows",
            },
        },
    ],
}

IMPORT_REFERENCE = {
    "pages": [
        {
            "id": 999,
            "name": "Tammy Hall",
            "order": 1,
            "path": "/test",
            "path_params": {},
            "query_params": [],
            "visibility": Page.VISIBILITY_TYPES.ALL.value,
            "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
            "roles": [],
            "graph": {
                "0": 998,
                "998": {"next": {"": [999]}},
                "999": {"next": {"": [1000]}},
                "1000": {"next": {"": [500]}},
                "500": {"children": {"0": [501], "1": [502]}},
                "501": {},
                "502": {},
            },
            "workflow_actions": [
                {
                    "id": 123,
                    "order": 1,
                    "page_id": 999,
                    "element_id": 998,
                    "event": "click",
                    "type": "notification",
                    "description": "'hello'",
                    "title": "'there'",
                }
            ],
            "elements": [
                {
                    "id": 998,
                    "type": "heading",
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "order": 1,
                    "value": "'foo'",
                    "level": 2,
                    "roles": [],
                    "role_type": "allow_all",
                },
                {
                    "id": 999,
                    "type": "text",
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "order": 2,
                    "value": "",
                    "roles": [],
                    "role_type": "allow_all",
                },
                {
                    "id": 1000,
                    "type": "table",
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "items_per_page": 42,
                    "order": 2.5,
                    "data_source_id": 5,
                    "roles": [],
                    "role_type": "allow_all",
                    "fields": [
                        {
                            "name": "F 1",
                            "type": "text",
                            "styles": {},
                            "config": {"value": "get('current_record.field_25')"},
                            "uid": str(uuid.uuid4()),
                        },
                        {
                            "name": "F 2",
                            "type": "link",
                            "styles": {},
                            "uid": str(uuid.uuid4()),
                            "config": {
                                "page_parameters": [],
                                # "query_parameters": [],
                                "navigation_type": "custom",
                                "navigate_to_page_id": None,
                                "navigate_to_url": "get('current_record.field_25')",
                                "link_name": "'Test'",
                                "target": "self",
                                "variant": LinkElement.VARIANTS.BUTTON,
                            },
                        },
                    ],
                    "property_options": [],
                },
                {
                    "id": 502,
                    "type": "text",
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "style_padding_top": 10,
                    "style_padding_bottom": 10,
                    "order": 1.5,
                    "value": "'test'",
                    "roles": [],
                    "role_type": "allow_all",
                },
                {
                    "id": 500,
                    "type": "column",
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "style_padding_top": 10,
                    "style_padding_bottom": 10,
                    "order": 3,
                    "column_amount": 3,
                    "column_weights": [],
                    "column_stacking": {
                        "smartphone": "stacked",
                        "tablet": "horizontal",
                        "desktop": "horizontal",
                    },
                    "layout_type": "auto",
                    "column_gap": 50,
                    "alignment": "top",
                    "roles": [],
                    "role_type": "allow_all",
                },
                {
                    "id": 501,
                    "type": "text",
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "style_padding_top": 10,
                    "style_padding_bottom": 10,
                    "order": 1,
                    "value": "'test'",
                    "roles": [],
                    "role_type": "allow_all",
                },
            ],
            "data_sources": [
                {
                    "id": 4,
                    "name": "source 0",
                    "order": "1.00000000000000000000",
                    "service": None,
                },
                {
                    "id": 5,
                    "name": "source 1",
                    "order": "2.00000000000000000000",
                    "service": {
                        "id": 17,
                        "integration_id": None,
                        "view_id": None,
                        "table_id": None,
                        "search_query": "",
                        "filter_type": "AND",
                        "type": "local_baserow_list_rows",
                    },
                },
            ],
        },
        PAGE_2_IMPORT_REFERENCE,
    ],
    "integrations": [
        {
            "authorized_user": "test@baserow.io",
            "id": 42,
            "name": "test",
            "order": "1.00000000000000000000",
            "type": "local_baserow",
        },
    ],
    "user_sources": [
        {
            "auth_providers": [],
            "email_field_id": None,
            "id": 42,
            "integration_id": 42,
            "name": "My user source",
            "name_field_id": None,
            "order": "1.00000000000000000000",
            "table_id": None,
            "type": "local_baserow",
        },
    ],
    "theme": {
        "body_text_color": "#ccccccff",
        "body_font_size": 14,
        "body_text_alignment": "left",
        "primary_color": "#ccccccff",
        "secondary_color": "#ccccccff",
        "border_color": "#ccccccff",
        "heading_1_font_size": 25,
        "heading_1_text_color": "#ccccccff",
        "heading_1_text_alignment": "left",
        "heading_2_font_size": 21,
        "heading_2_text_color": "#ccccccff",
        "heading_2_text_alignment": "left",
        "heading_3_font_size": 17,
        "heading_3_text_color": "#ccccccff",
        "heading_3_text_alignment": "left",
        "heading_4_font_size": 16,
        "heading_4_text_color": "#ccccccff",
        "heading_4_text_alignment": "left",
        "heading_5_font_size": 14,
        "heading_5_text_color": "#ccccccff",
        "heading_5_text_alignment": "left",
        "heading_6_font_size": 14,
        "heading_6_text_color": "#ccccccff",
        "heading_6_text_alignment": "left",
        "button_background_color": "#ccccccff",
        "button_hover_background_color": "#ccccccff",
        "button_alignment": "left",
        "button_width": "auto",
        "image_alignment": "left",
        "image_constraint": "contain",
        "image_max_height": None,
        "image_max_width": 100,
        "link_alignment": "left",
        "link_text_color": "primary",
        "link_hover_text_color": "#ccccccff",
        "link_active_text_color": "#275d9f",
    },
    "id": 999,
    "name": "Holly Sherman",
    "order": 0,
    "type": "builder",
    "login_page": PAGE_2_IMPORT_REFERENCE,
}


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("breakpoints", "error_field"),
    [
        (None, "non_field_errors"),
        ({"mobile": 640}, "tablet"),
        ({"mobile": 640, "tablet": "1024"}, "tablet"),
        ({"mobile": 319, "tablet": 1024}, "mobile"),
        ({"mobile": 1024, "tablet": 640}, "tablet"),
        ({"mobile": 640, "tablet": 1024, "laptop": []}, "laptop"),
    ],
)
def test_builder_application_import_rejects_invalid_breakpoints(
    data_fixture, breakpoints, error_field
):
    user = data_fixture.create_user(email="test@baserow.io")
    workspace = data_fixture.create_workspace(user=user)
    serialized_values = deepcopy(IMPORT_REFERENCE)
    serialized_values["breakpoints"] = breakpoints

    with pytest.raises(BuilderBreakpointsValidationError) as exc_info:
        BuilderApplicationType().import_serialized(
            workspace,
            serialized_values,
            ImportExportConfig(include_permission_data=True),
            {},
        )

    assert error_field in exc_info.value.errors
    assert not Builder.objects.filter(workspace=workspace).exists()


COMPAT_PAGE_2_IMPORT_REFERENCE = {
    "id": 998,
    "name": "Megan Clark",
    "order": 2,
    "path": "/test2",
    "path_params": {},
    "workflow_actions": [],
    "shared": False,
    "visibility": Page.VISIBILITY_TYPES.ALL.value,
    "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
    "roles": [],
    # No "graph" key — old format
    "elements": [
        {
            "id": 997,
            "type": "heading",
            "parent_element_id": None,
            "place_in_container": None,
            "style_background": "none",
            "style_background_color": "#ffffffff",
            "style_border_bottom_color": "border",
            "style_border_bottom_size": 0,
            "style_border_top_color": "border",
            "style_border_top_size": 0,
            "style_width": "normal",
            "style_width_child": "normal",
            "order": 1,
            "value": "",
            "level": 1,
            "roles": [],
            "role_type": "allow_all",
        }
    ],
    "data_sources": [
        {
            "id": 1,
            "name": "source 2",
            "order": "1.00000000000000000000",
            "service": {
                "id": 1,
                "integration_id": 42,
                "row_id": "",
                "view_id": None,
                "table_id": None,
                "search_query": "",
                "filter_type": "AND",
                "type": "local_baserow_get_row",
            },
        },
        {
            "id": 3,
            "name": "source 3",
            "order": "2.00000000000000000000",
            "service": {
                "id": 2,
                "default_result_count": 20,
                "integration_id": 42,
                "view_id": None,
                "table_id": None,
                "search_query": "",
                "filter_type": "AND",
                "type": "local_baserow_list_rows",
            },
        },
    ],
}

COMPAT_IMPORT_REFERENCE = {
    "pages": [
        {
            "id": 999,
            "name": "Tammy Hall",
            "order": 1,
            "path": "/test",
            "path_params": {},
            "query_params": [],
            "visibility": Page.VISIBILITY_TYPES.ALL.value,
            "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
            "roles": [],
            # No "graph" key — old format
            "workflow_actions": [
                {
                    "id": 123,
                    "order": 1,
                    "page_id": 999,
                    "element_id": 998,
                    "event": "click",
                    "type": "notification",
                    "description": "'hello'",
                    "title": "'there'",
                }
            ],
            "elements": [
                {
                    "id": 998,
                    "type": "heading",
                    "parent_element_id": None,
                    "place_in_container": None,
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "order": 1,
                    "value": "'foo'",
                    "level": 2,
                    "roles": [],
                    "role_type": "allow_all",
                },
                {
                    "id": 999,
                    "type": "text",
                    "parent_element_id": None,
                    "place_in_container": None,
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "order": 2,
                    "value": "",
                    "roles": [],
                    "role_type": "allow_all",
                },
                {
                    "id": 1000,
                    "type": "table",
                    "parent_element_id": None,
                    "place_in_container": None,
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "items_per_page": 42,
                    "order": 2.5,
                    "data_source_id": 5,
                    "roles": [],
                    "role_type": "allow_all",
                    "fields": [
                        {
                            "name": "F 1",
                            "type": "text",
                            "styles": {},
                            "config": {"value": "get('current_record.field_25')"},
                            "uid": str(uuid.uuid4()),
                        },
                        {
                            "name": "F 2",
                            "type": "link",
                            "styles": {},
                            "uid": str(uuid.uuid4()),
                            "config": {
                                "page_parameters": [],
                                "navigation_type": "custom",
                                "navigate_to_page_id": None,
                                "navigate_to_url": "get('current_record.field_25')",
                                "link_name": "'Test'",
                                "target": "self",
                                "variant": LinkElement.VARIANTS.BUTTON,
                            },
                        },
                    ],
                    "property_options": [],
                },
                {
                    "id": 502,
                    "type": "text",
                    "parent_element_id": 500,
                    "place_in_container": "1",
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "style_padding_top": 10,
                    "style_padding_bottom": 10,
                    "order": 1.5,
                    "value": "'test'",
                    "roles": [],
                    "role_type": "allow_all",
                },
                {
                    "id": 500,
                    "type": "column",
                    "parent_element_id": None,
                    "place_in_container": None,
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "style_padding_top": 10,
                    "style_padding_bottom": 10,
                    "order": 3,
                    "column_amount": 3,
                    "column_gap": 50,
                    "alignment": "top",
                    "roles": [],
                    "role_type": "allow_all",
                },
                {
                    "id": 501,
                    "type": "text",
                    "parent_element_id": 500,
                    "place_in_container": "0",
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "style_padding_top": 10,
                    "style_padding_bottom": 10,
                    "order": 1,
                    "value": "'test'",
                    "roles": [],
                    "role_type": "allow_all",
                },
            ],
            "data_sources": [
                {
                    "id": 4,
                    "name": "source 0",
                    "order": "1.00000000000000000000",
                    "service": None,
                },
                {
                    "id": 5,
                    "name": "source 1",
                    "order": "2.00000000000000000000",
                    "service": {
                        "id": 17,
                        "integration_id": None,
                        "view_id": None,
                        "table_id": None,
                        "search_query": "",
                        "filter_type": "AND",
                        "type": "local_baserow_list_rows",
                    },
                },
            ],
        },
        COMPAT_PAGE_2_IMPORT_REFERENCE,
    ],
    "integrations": [
        {
            "authorized_user": "test@baserow.io",
            "id": 42,
            "name": "test",
            "order": "1.00000000000000000000",
            "type": "local_baserow",
        },
    ],
    "user_sources": [
        {
            "auth_providers": [],
            "email_field_id": None,
            "id": 42,
            "integration_id": 42,
            "name": "My user source",
            "name_field_id": None,
            "order": "1.00000000000000000000",
            "table_id": None,
            "type": "local_baserow",
        },
    ],
    "theme": {
        "body_text_color": "#ccccccff",
        "body_font_size": 14,
        "body_text_alignment": "left",
        "primary_color": "#ccccccff",
        "secondary_color": "#ccccccff",
        "border_color": "#ccccccff",
        "heading_1_font_size": 25,
        "heading_1_text_color": "#ccccccff",
        "heading_1_text_alignment": "left",
        "heading_2_font_size": 21,
        "heading_2_text_color": "#ccccccff",
        "heading_2_text_alignment": "left",
        "heading_3_font_size": 17,
        "heading_3_text_color": "#ccccccff",
        "heading_3_text_alignment": "left",
        "heading_4_font_size": 16,
        "heading_4_text_color": "#ccccccff",
        "heading_4_text_alignment": "left",
        "heading_5_font_size": 14,
        "heading_5_text_color": "#ccccccff",
        "heading_5_text_alignment": "left",
        "heading_6_font_size": 14,
        "heading_6_text_color": "#ccccccff",
        "heading_6_text_alignment": "left",
        "button_background_color": "#ccccccff",
        "button_hover_background_color": "#ccccccff",
        "button_alignment": "left",
        "button_width": "auto",
        "image_alignment": "left",
        "image_constraint": "contain",
        "image_max_height": None,
        "image_max_width": 100,
        "link_alignment": "left",
        "link_text_color": "primary",
        "link_hover_text_color": "#ccccccff",
        "link_active_text_color": "#275d9f",
    },
    "id": 999,
    "name": "Holly Sherman",
    "order": 0,
    "type": "builder",
    "login_page": COMPAT_PAGE_2_IMPORT_REFERENCE,
}


IMPORT_REFERENCE_COMPLEX = {
    "pages": [
        {
            "id": 998,
            "name": "Megan Clark",
            "order": 2,
            "path": "/test2",
            "path_params": {},
            "workflow_actions": [],
            "visibility": Page.VISIBILITY_TYPES.ALL.value,
            "role_type": Page.ROLE_TYPES.ALLOW_ALL.value,
            "roles": [],
            "graph": {
                "0": 997,
                "997": {},
            },
            "elements": [
                {
                    "id": 997,
                    "type": "heading",
                    "style_background": "none",
                    "style_background_color": "#ffffffff",
                    "style_border_bottom_color": "border",
                    "style_border_bottom_size": 0,
                    "style_border_top_color": "border",
                    "style_border_top_size": 0,
                    "style_width": "normal",
                    "style_width_child": "normal",
                    "order": 1,
                    "value": "",
                    "level": 1,
                    "roles": [],
                    "role_type": "allow_all",
                }
            ],
            "data_sources": [
                {
                    "id": 1,
                    "name": "source 2",
                    "order": "1.00000000000000000000",
                    "service": {
                        "id": 1,
                        "integration_id": 42,
                        "row_id": "",
                        "view_id": None,
                        "table_id": None,
                        "search_query": "",
                        "filter_type": "AND",
                        "type": "local_baserow_get_row",
                    },
                },
                {
                    "id": 3,
                    "name": "source 3",
                    "order": "2.00000000000000000000",
                    "service": {
                        "id": 2,
                        "integration_id": 42,
                        "view_id": None,
                        "table_id": None,
                        "search_query": "",
                        "filter_type": "AND",
                        "type": "local_baserow_list_rows",
                    },
                },
            ],
        },
    ],
    "integrations": [
        {
            "authorized_user": "test@baserow.io",
            "id": 42,
            "name": "test",
            "order": "1.00000000000000000000",
            "type": "local_baserow",
        },
    ],
    "user_sources": [
        {
            "auth_providers": [],
            "email_field_id": None,
            "id": 42,
            "integration_id": 42,
            "name": "My user source",
            "name_field_id": None,
            "order": "1.00000000000000000000",
            "table_id": None,
            "type": "local_baserow",
        },
    ],
    "theme": {
        "primary_color": "#ccccccff",
        "secondary_color": "#ccccccff",
        "border_color": "#ccccccff",
        "heading_1_font_size": 25,
        "heading_1_text_color": "#ccccccff",
        "heading_2_font_size": 21,
        "heading_2_color": "#ccccccff",  # Old property name
        "heading_3_font_size": 17,
        "heading_3_color": "#ccccccff",
    },
    "id": 999,
    "name": "Holly Sherman",
    "order": 0,
    "type": "builder",
}


@pytest.mark.django_db
def test_builder_application_import_with_element_referencing_trashed_data_source(
    data_fixture,
):
    user = data_fixture.create_user(email="test@baserow.io")
    workspace = data_fixture.create_workspace(user=user)
    builder = data_fixture.create_builder_application(workspace=workspace)
    page = data_fixture.create_builder_page(builder=builder)
    data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        page=page
    )
    data_fixture.create_builder_repeat_element(page=page, data_source=data_source)

    # Trash the page's only data source; the element keeps its dangling reference.
    TrashHandler.trash(user, workspace, builder, data_source)

    config = ImportExportConfig(include_permission_data=True)
    serialized = BuilderApplicationType().export_serialized(builder, config)
    serialized = json.loads(json.dumps(serialized))

    imported = BuilderApplicationType().import_serialized(
        workspace, serialized, config, {}
    )

    imported_page = imported.visible_pages.get(name=page.name)
    imported_element = imported_page.element_set.get().specific
    assert imported_element.data_source_id is None


@pytest.mark.django_db
def test_builder_application_imports_login_page(data_fixture):
    """Ensure the login_page is imported and saved to the builder."""

    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    builder = data_fixture.create_builder_application(user=user, workspace=workspace)
    page = data_fixture.create_builder_page(builder=builder, name="foo_login_page")
    builder.login_page = page
    builder.save()

    config = ImportExportConfig(include_permission_data=True)
    serialized = BuilderApplicationType().export_serialized(builder, config)

    new_builder = BuilderApplicationType().import_serialized(
        workspace, serialized, config, {}
    )

    assert new_builder.login_page.name == "foo_login_page"


@pytest.mark.django_db
def test_builder_application_passes_export_config_to_login_page(data_fixture):
    builder = data_fixture.create_builder_application()
    login_page = data_fixture.create_builder_page(builder=builder)
    builder.login_page = login_page
    builder.save()
    config = ImportExportConfig(
        include_permission_data=False,
        exclude_sensitive_data=True,
    )

    with (
        patch(
            "baserow.contrib.builder.application_types.PageHandler.get_pages",
            return_value=[],
        ),
        patch(
            "baserow.contrib.builder.application_types.PageHandler.export_page",
            return_value={},
        ) as export_page,
    ):
        BuilderApplicationType().export_serialized(builder, config)

    export_page.assert_called_once()
    assert export_page.call_args.args[0] == login_page
    assert export_page.call_args.kwargs["import_export_config"] is config


@pytest.mark.django_db
def test_builder_is_published(data_fixture):
    builder = data_fixture.create_builder_application()
    published_builder = data_fixture.create_builder_application(workspace=None)

    data_fixture.create_builder_custom_domain(
        builder=builder, published_to=published_builder
    )

    assert builder.is_published is False
    assert published_builder.is_published is True


@pytest.mark.django_db
def test_delete_builder_application_with_published_builder(data_fixture):
    builder = data_fixture.create_builder_application()
    builder_to = data_fixture.create_builder_application(workspace=None)
    domain1 = data_fixture.create_builder_custom_domain(
        builder=builder, published_to=builder_to
    )

    TrashHandler.permanently_delete(builder)

    assert Builder.objects.count() == 0


@pytest.mark.django_db
def test_builder_application_creation_does_not_register_an_action(data_fixture):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    assert Action.objects.count() == 0
    action_type_registry.get_by_type(CreateApplicationActionType).do(
        user,
        workspace,
        BuilderApplicationType.type,
        name="No actions please",
        init_with_data=False,
    )
    assert Action.objects.count() == 0


@pytest.mark.django_db
def test_builder_application_creation_uses_first_customers_table(data_fixture):
    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    builder = data_fixture.create_builder_application(workspace=workspace)
    database = data_fixture.create_database_application(workspace=workspace)
    table1 = data_fixture.create_database_table(database=database, name="Customers")
    data_fixture.create_text_field(table=table1, name="Name")
    data_fixture.create_text_field(table=table1, name="Last name")
    _ = data_fixture.create_database_table(database=database, name="Customers")
    _ = data_fixture.create_database_table(database=database, name="Customers")

    builder_init = BuilderApplicationTypeInitApplication(user, builder)
    target_table = builder_init.get_target_table()
    assert target_table == table1


@pytest.mark.django_db
def test_builder_application_exports_file_with_zip_file(
    data_fixture, api_client, tmpdir
):
    """
    Test that ensures any uploaded files are exported using a
    zip_file without errors.
    """

    user, token = data_fixture.create_user_and_token()
    image_file = data_fixture.create_user_file(is_image=True)
    builder = data_fixture.create_builder_application(
        user=user, favicon_file=image_file
    )
    page = data_fixture.create_builder_page(builder=builder)

    ThemeHandler().update_theme(
        builder,
        page_background_file=image_file,
    )

    data_fixture.create_builder_image_element(
        page=page,
        image_file=image_file,
    )

    zip_file = ExportZipFile(
        compress_level=settings.BASEROW_DEFAULT_ZIP_COMPRESS_LEVEL,
        compress_type=zipstream.ZIP_DEFLATED,
    )

    # Ensure Builder app (including the ImageElement) is exported without
    # raising any exceptions.
    serialized = BuilderApplicationType().export_serialized(
        builder, ImportExportConfig(include_permission_data=True), files_zip=zip_file
    )

    serialized_file = {
        "name": image_file.name,
        "original_name": image_file.original_name,
    }
    assert serialized["favicon_file"] == serialized_file
    assert serialized["theme"]["page_background_file_id"] == serialized_file
    visible_pages = [page for page in serialized["pages"] if not page["shared"]]
    serialized_image_element = visible_pages[0]["elements"][0]
    assert serialized_image_element["image_source_type"] == "upload"
    assert serialized_image_element["image_file_id"] == serialized_file


@pytest.mark.django_db
def test_get_default_application_urls(data_fixture):
    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(workspace=None)
    domain1 = data_fixture.create_builder_custom_domain(
        builder=builder, published_to=builder_to, domain_name="mytest.com"
    )

    assert builder.get_type().get_application_urls(builder) == [
        f"http://localhost:3000/builder/preview/{builder.id}/"
    ]
    assert builder_to.get_type().get_application_urls(builder_to) == [
        "http://mytest.com:3000",
        f"http://localhost:3000/builder/preview/{builder.id}/",
    ]


@pytest.mark.django_db
def test_get_application_id_for_url(data_fixture, settings):
    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    builder_to = data_fixture.create_builder_application(workspace=None)
    domain1 = data_fixture.create_builder_custom_domain(
        builder=builder, published_to=builder_to, domain_name="mytest.com"
    )

    assert (
        builder.get_type().get_application_id_for_url("http://localhost:3000/") is None
    )
    assert (
        builder.get_type().get_application_id_for_url(
            f"{settings.BUILDER_PREVIEW_URL}/builder/preview/{builder.id}/"
        )
        == builder.id
    )
    assert (
        builder.get_type().get_application_id_for_url(
            f"http://mytest.com/something/somethingelse/"
        )
        == builder_to.id
    )


@pytest.mark.django_db
@pytest.mark.parametrize("exclude_sensitive_data", [True, False])
def test_builder_export_passes_config_to_elements_and_theme(
    data_fixture, monkeypatch, exclude_sensitive_data
):
    """Element and theme types can redact values during a full Builder export."""

    page = data_fixture.create_builder_page()
    element = data_fixture.create_builder_heading_element(page=page, value="Private")
    theme_type = theme_config_block_registry.get("typography")
    theme = getattr(page.builder, theme_type.related_name_in_builder_model)
    monkeypatch.setattr(element.get_type(), "sensitive_fields", ["value"])
    monkeypatch.setattr(theme_type, "sensitive_fields", ["heading_1_font_family"])

    exported = BuilderApplicationType().export_serialized(
        page.builder,
        ImportExportConfig(
            include_permission_data=False,
            exclude_sensitive_data=exclude_sensitive_data,
        ),
    )

    exported_page = next(p for p in exported["pages"] if p["id"] == page.id)
    assert exported_page["elements"][0]["value"] == (
        None if exclude_sensitive_data else element.value
    )
    assert exported["theme"]["heading_1_font_family"] == (
        None if exclude_sensitive_data else theme.heading_1_font_family
    )
    element.refresh_from_db()
    theme.refresh_from_db()
    assert element.value["formula"] == "Private"
    assert theme.heading_1_font_family is not None


@pytest.mark.django_db
@pytest.mark.parametrize(
    "config_values,expected_untrusted",
    [
        ({}, True),
        ({"is_user_template": True}, True),
        ({"is_user_template": True, "is_duplicate": True}, False),
        ({"is_user_template": True, "is_publishing": True}, False),
        ({"is_user_template": True, "is_template": True}, False),
        ({"is_duplicate": True}, False),
        ({"is_publishing": True}, False),
        ({"is_template": True}, False),
    ],
)
@pytest.mark.parametrize("already_untrusted", [False, True])
@pytest.mark.parametrize("has_untrusted_content", [False, True])
def test_application_content_trust_export_import(
    data_fixture,
    config_values,
    expected_untrusted,
    already_untrusted,
    has_untrusted_content,
):
    """Only active external content needs consent; internal copies retain restrictions."""

    builder = data_fixture.create_builder_application(
        untrusted_content=already_untrusted
    )
    if has_untrusted_content:
        page = data_fixture.create_builder_page(builder=builder)
        data_fixture.create_builder_iframe_element(page=page)
    expected_untrusted_on_import = expected_untrusted
    expected_untrusted = (
        has_untrusted_content if expected_untrusted else already_untrusted
    )
    config = ImportExportConfig(include_permission_data=False, **config_values)
    application_type = BuilderApplicationType()
    serialized = application_type.export_serialized(builder, config)
    if expected_untrusted_on_import:
        # An external import detects it again, so the file never carries it.
        assert "untrusted_content" not in serialized
    else:
        assert serialized["untrusted_content"] is already_untrusted
    builder.refresh_from_db()
    assert builder.untrusted_content is already_untrusted

    imported = application_type.import_serialized(
        builder.workspace, serialized, config, {}
    )
    imported.refresh_from_db()
    assert imported.untrusted_content is expected_untrusted


@pytest.mark.django_db
@pytest.mark.parametrize("serialized_flag", [None, False])
def test_external_import_cannot_bypass_content_restrictions(
    data_fixture, serialized_flag
):
    """Both legacy files and files claiming trust need explicit installer consent."""

    builder = data_fixture.create_builder_application()
    page = data_fixture.create_builder_page(builder=builder)
    data_fixture.create_builder_iframe_element(page=page)
    application_type = BuilderApplicationType()
    config = ImportExportConfig(include_permission_data=False)
    serialized = application_type.export_serialized(builder, config)
    if serialized_flag is None:
        assert "untrusted_content" not in serialized
    else:
        serialized["untrusted_content"] = serialized_flag

    imported = application_type.import_serialized(
        builder.workspace, serialized, config, {}
    )
    assert imported.untrusted_content is True


@pytest.mark.django_db
def test_deferred_content_detection_is_isolated_per_builder(data_fixture):
    """A later safe import/export cannot overwrite an earlier import's detection."""

    from baserow.core.deferred_callbacks import deferred_callback_context

    application_type = BuilderApplicationType()
    config = ImportExportConfig(include_permission_data=False)
    unsafe = data_fixture.create_builder_application()
    page = data_fixture.create_builder_page(builder=unsafe)
    data_fixture.create_builder_iframe_element(page=page)
    safe = data_fixture.create_builder_application()
    serialized_unsafe = application_type.export_serialized(unsafe, config)
    serialized_safe = application_type.export_serialized(safe, config)
    serialized_unsafe["untrusted_content"] = False

    with deferred_callback_context():
        imported_unsafe = application_type.import_serialized(
            unsafe.workspace, serialized_unsafe, config, {}
        )
        imported_safe = application_type.import_serialized(
            safe.workspace, serialized_safe, config, {}
        )
        application_type.export_serialized(safe, config)

    assert imported_unsafe.untrusted_content is True
    assert imported_safe.untrusted_content is False
    imported_unsafe.refresh_from_db()
    imported_safe.refresh_from_db()
    assert imported_unsafe.untrusted_content is True
    assert imported_safe.untrusted_content is False

    from baserow.contrib.builder.elements.models import IFrameElement

    imported_iframe = IFrameElement.objects.get(page__builder=imported_unsafe)
    assert imported_unsafe.import_report == [
        {
            "type": "iframe",
            "id": imported_iframe.id,
            "page_id": imported_iframe.page_id,
            "page_name": imported_iframe.page.name,
        }
    ]
    assert imported_iframe.id != page.element_set.get().id
    assert imported_safe.import_report == []


@pytest.mark.django_db
@pytest.mark.parametrize(
    "install_config_values",
    [
        # Template sync.
        {"is_template": True, "reduce_disk_space_usage": True},
        # Template install.
        {"is_duplicate": True, "is_template": True},
    ],
)
def test_official_template_with_active_content_installs_trusted(
    data_fixture, install_config_values
):
    """
    Official templates are written by `export_workspace_applications`, an external
    export, and installed as internal copies that keep the trust of the file.
    """

    workspace = data_fixture.create_workspace()
    builder = data_fixture.create_builder_application(workspace=workspace)
    page = data_fixture.create_builder_page(builder=builder)
    data_fixture.create_builder_iframe_element(page=page)
    exported = CoreHandler().export_workspace_applications(
        workspace, files_buffer=BytesIO(), import_export_config=cli_import_export_config
    )
    assert "untrusted_content" not in exported[0]

    applications, _ = CoreHandler().import_applications_to_workspace(
        data_fixture.create_workspace(),
        exported,
        BytesIO(),
        ImportExportConfig(include_permission_data=False, **install_config_values),
    )

    installed = Builder.objects.get(id=applications[0].id)
    assert installed.untrusted_content is False


@pytest.mark.django_db
@pytest.mark.parametrize("login_page", ["other_builder", "shared"])
def test_update_builder_refuses_a_login_page_it_does_not_own(data_fixture, login_page):
    from rest_framework.exceptions import ValidationError

    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    other = data_fixture.create_builder_application(user=user)
    page = (
        data_fixture.create_builder_page(builder=other)
        if login_page == "other_builder"
        else builder.shared_page
    )

    with pytest.raises(ValidationError):
        CoreHandler().update_application(user, builder, login_page_id=page.id)

    builder.refresh_from_db()
    assert builder.login_page_id is None


@pytest.mark.django_db
def test_update_builder_sets_and_clears_its_login_page(data_fixture):
    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    page = data_fixture.create_builder_page(builder=builder)

    CoreHandler().update_application(user, builder, login_page_id=page.id)
    assert builder.login_page_id == page.id

    CoreHandler().update_application(user, builder, login_page_id=None)
    assert builder.login_page_id is None


@pytest.mark.django_db
def test_create_builder_refuses_a_login_page(data_fixture):
    from rest_framework.exceptions import ValidationError

    user = data_fixture.create_user()
    workspace = data_fixture.create_workspace(user=user)
    page = data_fixture.create_builder_page(user=user)

    with pytest.raises(ValidationError):
        CoreHandler().create_application(
            user, workspace, type_name="builder", login_page_id=page.id
        )

    assert not Builder.objects.filter(workspace=workspace).exists()


@pytest.mark.django_db
def test_formula_examples_of_a_data_source_filter_include_earlier_data_sources(
    data_fixture,
):
    user, _ = data_fixture.create_user_and_token()
    table = data_fixture.create_database_table(user=user)
    data_fixture.create_text_field(table=table, name="Name", primary=True)
    page = data_fixture.create_builder_page(
        user=user, path="/task/:id", path_params=[{"name": "id", "type": "numeric"}]
    )
    shared = data_fixture.create_builder_local_baserow_list_rows_data_source(
        page=page.builder.shared_page, table=table
    )
    earlier = data_fixture.create_builder_local_baserow_list_rows_data_source(
        page=page, table=table
    )
    data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        page=page, table=table
    )
    later = data_fixture.create_builder_local_baserow_list_rows_data_source(
        page=page, table=table
    )

    examples = BuilderApplicationType().get_formula_examples(user, data_source)

    context = examples.get_formula_context()
    assert f"data_source.{shared.id}" in context
    assert f"data_source.{earlier.id}" in context
    assert f"data_source.{data_source.id}" not in context
    assert f"data_source.{later.id}" not in context
    assert "page_parameter" in context
    assert f"data_source.{earlier.id}" in examples.get_context_metadata()
