import json
from unittest.mock import MagicMock, Mock, patch

from django.http import HttpRequest

import pytest

from baserow.contrib.builder.data_sources.builder_dispatch_context import (
    BuilderDispatchContext,
)
from baserow.contrib.builder.data_sources.exceptions import (
    DataSourceRefinementForbidden,
)
from baserow.contrib.builder.elements.element_types import collection_element_types
from baserow.core.services.utils import ServiceAdhocRefinements


def fake_workspace():
    return Mock(id=-1)


def fake_page():
    return Mock(builder=Mock(get_workspace=Mock(return_value=fake_workspace())))


def test_dispatch_context_page_range():
    request = HttpRequest()
    request.GET = {"offset": 42, "count": 42}

    dispatch_context = BuilderDispatchContext(request, fake_page())

    assert dispatch_context.range(None) == (42, 42)

    request.GET = {"offset": "foo", "count": "bar"}

    dispatch_context = BuilderDispatchContext(request, fake_page())

    assert dispatch_context.range(None) == (0, None)

    request.GET = {"offset": "-20", "count": "-10"}

    dispatch_context = BuilderDispatchContext(request, fake_page())

    assert dispatch_context.range(None) == (0, 0)


@pytest.mark.django_db
def test_dispatch_context_element_type(data_fixture):
    element = data_fixture.create_builder_repeat_element()
    element_type = element.get_type()

    dispatch_context = BuilderDispatchContext(HttpRequest(), Mock())
    assert dispatch_context.element_type is None

    fake_request = HttpRequest()
    fake_request.data = {
        "metadata": json.dumps(
            {
                "data_source": {"element": element.id},
            }
        )
    }
    dispatch_context = BuilderDispatchContext(fake_request, element.page)
    assert dispatch_context.element_type == element_type


def test_dispatch_context_search_query():
    request = HttpRequest()
    request.GET["search_query"] = "foobar"
    dispatch_context = BuilderDispatchContext(request, fake_page())
    assert dispatch_context.search_query() == "foobar"


@pytest.mark.django_db
def test_dispatch_context_is_adhoc_refinable(data_fixture):
    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    page = data_fixture.create_builder_page(user=user, builder=builder)
    data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        user=user, page=page
    )
    other_data_source = data_fixture.create_builder_local_baserow_list_rows_data_source(
        user=user, page=page
    )
    request = HttpRequest()

    # Without a targeted data source, any service is adhoc refinable.
    dispatch_context = BuilderDispatchContext(request, page)
    assert dispatch_context.is_adhoc_refinable(data_source.service) is True

    # With a targeted data source, only its own service is adhoc refinable.
    dispatch_context = BuilderDispatchContext(request, page, data_source=data_source)
    assert dispatch_context.is_adhoc_refinable(data_source.service) is True
    assert dispatch_context.is_adhoc_refinable(other_data_source.service) is False


@pytest.mark.django_db
@pytest.mark.parametrize("collection_element_type", collection_element_types())
def test_dispatch_context_is_publicly_searchable(collection_element_type, data_fixture):
    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    page = data_fixture.create_builder_page(user=user, builder=builder)
    element = collection_element_type.model_class.objects.create(page=page)
    fake_request = HttpRequest()
    fake_request.data = {
        "metadata": json.dumps(
            {
                "data_source": {"element": element.id},
            }
        )
    }
    dispatch_context = BuilderDispatchContext(fake_request, page)
    assert (
        dispatch_context.is_publicly_searchable
        == collection_element_type.is_publicly_searchable
    )


@pytest.mark.django_db
def test_dispatch_context_searchable_fields(data_fixture):
    user = data_fixture.create_user()
    page = data_fixture.create_builder_page(user=user)
    dispatch_context = BuilderDispatchContext(HttpRequest(), page)
    with pytest.raises(DataSourceRefinementForbidden):
        dispatch_context.searchable_fields()
    element = data_fixture.create_builder_table_element(page=page)
    element.property_options.create(schema_property="name", searchable=True)
    element.property_options.create(schema_property="location", searchable=True)
    element.property_options.create(schema_property="top_secret", searchable=False)

    fake_request = HttpRequest()
    fake_request.data = {
        "metadata": json.dumps(
            {
                "data_source": {"element": element.id},
            }
        )
    }

    dispatch_context = BuilderDispatchContext(fake_request, page)
    assert dispatch_context.searchable_fields() == ["name", "location"]


@pytest.mark.django_db
@pytest.mark.parametrize("collection_element_type", collection_element_types())
def test_dispatch_context_is_publicly_filterable(collection_element_type, data_fixture):
    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    page = data_fixture.create_builder_page(user=user, builder=builder)
    element = collection_element_type.model_class.objects.create(page=page)

    fake_request = HttpRequest()
    fake_request.data = {
        "metadata": json.dumps(
            {
                "data_source": {"element": element.id},
            }
        )
    }

    dispatch_context = BuilderDispatchContext(fake_request, page)
    assert (
        dispatch_context.is_publicly_filterable
        == collection_element_type.is_publicly_filterable
    )


def test_dispatch_context_filters():
    request = HttpRequest()
    filter_data = {
        "groups": [],
        "filter_type": "AND",
        "filters": [
            {
                "field": 123,
                "type": "contains",
                "value": "Alexa",
            }
        ],
    }
    request.GET["filters"] = filter_data
    dispatch_context = BuilderDispatchContext(request, fake_page())
    assert dispatch_context.filters() == filter_data


@pytest.mark.django_db
@pytest.mark.parametrize("collection_element_type", collection_element_types())
def test_dispatch_context_is_publicly_sortable(collection_element_type, data_fixture):
    user = data_fixture.create_user()
    builder = data_fixture.create_builder_application(user=user)
    page = data_fixture.create_builder_page(user=user, builder=builder)
    element = collection_element_type.model_class.objects.create(page=page)

    fake_request = HttpRequest()
    fake_request.data = {
        "metadata": json.dumps(
            {
                "data_source": {"element": element.id},
            }
        )
    }

    dispatch_context = BuilderDispatchContext(fake_request, page)
    assert (
        dispatch_context.is_publicly_sortable
        == collection_element_type.is_publicly_sortable
    )


def test_dispatch_context_sortings():
    request = HttpRequest()
    request.GET["order_by"] = "-field_1,-field_2"
    dispatch_context = BuilderDispatchContext(request, fake_page())
    assert dispatch_context.sortings() == "-field_1,-field_2"


@pytest.mark.parametrize(
    "only_expose_public_allowed_properties",
    (
        [True],
        [True],
        [False],
        [False],
    ),
)
@patch("baserow.contrib.builder.handler.get_builder_used_property_names")
def test_builder_dispatch_context_field_names_computed_on_param(
    mock_get_builder_used_property_names,
    only_expose_public_allowed_properties,
):
    """
    Test the BuilderDispatchContext::public_allowed_properties property.

    Ensure that the public_allowed_properties property is computed
    depending on the param.
    """

    mock_field_names = ["field_123"]
    mock_get_builder_used_property_names.return_value = mock_field_names

    mock_request = HttpRequest()
    mock_request.user_source_user = MagicMock()
    mock_request.user_source_user.is_anonymous = True
    mock_page = MagicMock()
    mock_page.builder = MagicMock()

    dispatch_context = BuilderDispatchContext(
        mock_request,
        mock_page,
        only_expose_public_allowed_properties=only_expose_public_allowed_properties,
    )

    if only_expose_public_allowed_properties:
        assert dispatch_context.public_allowed_properties == mock_field_names
        mock_get_builder_used_property_names.assert_called_once_with(
            mock_request.user_source_user, mock_page.builder
        )
    else:
        assert dispatch_context.public_allowed_properties is None
        mock_get_builder_used_property_names.assert_not_called()


@pytest.mark.django_db
@pytest.mark.parametrize(
    "property_option_params",
    [
        {
            "schema_property": "name",
            "filterable": True,
            "sortable": False,
            "searchable": False,
        },
        {
            "schema_property": "age",
            "filterable": False,
            "sortable": True,
            "searchable": False,
        },
        {
            "schema_property": "location",
            "filterable": False,
            "sortable": False,
            "searchable": True,
        },
    ],
)
def test_validate_filter_search_sort_fields(data_fixture, property_option_params):
    user = data_fixture.create_user()
    page = data_fixture.create_builder_page(user=user)
    element = data_fixture.create_builder_table_element(page=page)
    element.property_options.create(**property_option_params)

    fake_request = HttpRequest()
    fake_request.data = {
        "metadata": json.dumps(
            {
                "data_source": {"element": element.id},
            }
        )
    }

    dispatch_context = BuilderDispatchContext(fake_request, page)
    schema_property = property_option_params["schema_property"]
    for refinement in list(ServiceAdhocRefinements):
        model_field_name = ServiceAdhocRefinements.to_model_field(refinement)
        if property_option_params[model_field_name]:
            dispatch_context.validate_filter_search_sort_fields(
                [schema_property], refinement
            )
        else:
            with pytest.raises(DataSourceRefinementForbidden) as exc:
                dispatch_context.validate_filter_search_sort_fields(
                    [schema_property], refinement
                )
            assert (
                exc.value.args[0]
                == f"{schema_property} is not a {model_field_name} field."
            )


@pytest.mark.django_db
def test_get_element_property_options(data_fixture, django_assert_num_queries):
    user = data_fixture.create_user()
    page = data_fixture.create_builder_page(user=user)
    element = data_fixture.create_builder_table_element(page=page)
    element.property_options.create(
        schema_property="name", filterable=True, sortable=False, searchable=False
    )
    fake_request = HttpRequest()
    fake_request.data = {
        "metadata": json.dumps(
            {
                "data_source": {"element": element.id},
            }
        )
    }

    dispatch_context = BuilderDispatchContext(fake_request, page)
    assert dispatch_context.cache == {}
    with django_assert_num_queries(1):
        dispatch_context.get_element_property_options()
    assert dispatch_context.cache["element_property_options"] == {
        "name": {"filterable": True, "sortable": False, "searchable": False}
    }
    with django_assert_num_queries(0):
        dispatch_context.get_element_property_options()


def test_validate_filter_search_sort_fields_without_element():
    dispatch_context = BuilderDispatchContext(HttpRequest(), fake_page())
    with pytest.raises(DataSourceRefinementForbidden) as exc:
        dispatch_context.validate_filter_search_sort_fields(
            ["name"], ServiceAdhocRefinements.FILTER
        )
    assert (
        exc.value.args[0]
        == "An element is required to validate filter, search and sort fields."
    )


@pytest.mark.django_db
def test_validate_filter_search_sort_fields_without_collection_element(data_fixture):
    user = data_fixture.create_user()
    page = data_fixture.create_builder_page(user=user)
    element = data_fixture.create_builder_heading_element(page=page)
    fake_request = HttpRequest()
    fake_request.data = {
        "metadata": json.dumps(
            {
                "data_source": {"element": element.id},
            }
        )
    }

    dispatch_context = BuilderDispatchContext(fake_request, page)
    with pytest.raises(DataSourceRefinementForbidden) as exc:
        dispatch_context.validate_filter_search_sort_fields(
            ["name"], ServiceAdhocRefinements.FILTER
        )
    assert (
        exc.value.args[0] == "A collection element is required to validate filter, "
        "search and sort fields."
    )


@pytest.mark.django_db
def test_get_timezone_name_base(data_fixture):
    user = data_fixture.create_user()
    page = data_fixture.create_builder_page(user=user)

    fake_request = HttpRequest()

    dispatch_context = BuilderDispatchContext(fake_request, page)
    # Should default to UTC
    assert dispatch_context.get_timezone_name() == "UTC"


@pytest.mark.django_db
def test_get_timezone_name_specific(data_fixture):
    user = data_fixture.create_user()
    page = data_fixture.create_builder_page(user=user)

    fake_request = HttpRequest()
    fake_request.data = {
        "metadata": json.dumps(
            {
                "user": {"timezone": "Europe/Amsterdam"},
            }
        )
    }

    dispatch_context = BuilderDispatchContext(fake_request, page)
    # When provided by the frontend, should use the specific timezone
    assert dispatch_context.get_timezone_name() == "Europe/Amsterdam"
