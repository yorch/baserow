from types import SimpleNamespace

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

import pytest
from rest_framework.status import HTTP_200_OK, HTTP_400_BAD_REQUEST

from baserow.contrib.builder.elements.registries import element_type_registry
from baserow.contrib.builder.pages.handler import PageHandler
from baserow.contrib.builder_extras.element_types import (
    FileInputElementType,
    GraphElementType,
    HTMLElementType,
    is_allowed_content_type,
)
from baserow.contrib.builder_extras.models import FileInputElement
from baserow.core.formula.types import BaserowFormulaObject

F = BaserowFormulaObject.create


@pytest.fixture
def user_and_page(data_fixture):
    user, token = data_fixture.create_user_and_token()
    page = data_fixture.create_builder_page(user=user)
    return user, token, page


def create(api_client, token, page, payload):
    url = reverse("api:builder:element:list", kwargs={"page_id": page.id})
    return api_client.post(
        url, payload, format="json", HTTP_AUTHORIZATION=f"JWT {token}"
    )


def test_types_registered():
    for type_name in ["html", "graph", "input_file"]:
        assert element_type_registry.get(type_name)


@pytest.mark.django_db
def test_create_html_element(api_client, user_and_page):
    _, token, page = user_and_page
    response = create(
        api_client,
        token,
        page,
        {"type": "html", "html": {"formula": "'<b>hi</b>'", "mode": "simple"}},
    )
    assert response.status_code == HTTP_200_OK
    assert response.json()["html"]["formula"] == "'<b>hi</b>'"


@pytest.mark.django_db
def test_html_import_report_entry(data_fixture):
    page = data_fixture.create_builder_page()
    element_type = HTMLElementType()
    element = data_fixture.create_builder_element(
        HTMLElementType, page=page, html={"formula": "", "mode": "simple"}
    )
    assert element_type.get_import_report_entry(element) is None
    element.html = {"formula": "'<p>'", "mode": "simple"}
    assert element_type.get_import_report_entry(element) == {
        "type": "html",
        "id": element.id,
        "page_id": page.id,
        "page_name": page.name,
    }


@pytest.mark.django_db
def test_create_graph_element_and_validation(api_client, user_and_page):
    _, token, page = user_and_page
    series = {
        "label": {"formula": "'Revenue'", "mode": "simple"},
        "values": {"formula": "'1,2,3'", "mode": "simple"},
        "color": "primary",
        "chart_type": "LINE",
    }
    response = create(
        api_client,
        token,
        page,
        {
            "type": "graph",
            "labels": {"formula": "'a,b,c'", "mode": "simple"},
            "series": [series],
        },
    )
    assert response.status_code == HTTP_200_OK
    [created] = response.json()["series"]
    assert created["chart_type"] == "LINE"
    assert created["uid"]  # generated when missing
    assert created["label"]["formula"] == "'Revenue'"

    response = create(
        api_client,
        token,
        page,
        {"type": "graph", "series": [{"label": {"formula": "'x'"}}]},
    )
    assert response.status_code == HTTP_400_BAD_REQUEST
    assert "This field is required." in str(response.json())

    response = create(
        api_client,
        token,
        page,
        {"type": "graph", "series": [{**series, "chart_type": "PIE"}]},
    )
    assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.django_db
def test_graph_import_export_rewrites_series_formulas(data_fixture):
    page = data_fixture.create_builder_page()
    source_1 = data_fixture.create_builder_local_baserow_get_row_data_source()
    source_2 = data_fixture.create_builder_local_baserow_get_row_data_source()
    element = data_fixture.create_builder_element(
        GraphElementType,
        page=page,
        labels=F(f"get('data_source.{source_1.id}.field_1')"),
        series=[
            {
                "uid": "1",
                "label": F(f"get('data_source.{source_1.id}.field_1')"),
                "values": F(f"get('data_source.{source_1.id}.field_2')"),
                "color": "",
                "chart_type": "BAR",
            }
        ],
    )
    serialized = GraphElementType().export_serialized(element)
    [imported] = PageHandler().import_elements(
        page, [serialized], {"builder_data_sources": {source_1.id: source_2.id}}
    )
    assert imported.labels["formula"] == f"get('data_source.{source_2.id}.field_1')"
    assert (
        imported.series[0]["label"]["formula"]
        == f"get('data_source.{source_2.id}.field_1')"
    )
    assert (
        imported.series[0]["values"]["formula"]
        == f"get('data_source.{source_2.id}.field_2')"
    )


@pytest.mark.django_db
def test_create_file_input_element(api_client, user_and_page):
    _, token, page = user_and_page
    response = create(
        api_client,
        token,
        page,
        {
            "type": "input_file",
            "multiple": True,
            "max_filesize": 10,
            "allowed_filetypes": ["image/*", ".pdf"],
            "preview": True,
        },
    )
    assert response.status_code == HTTP_200_OK
    body = response.json()
    assert body["multiple"] is True
    assert body["max_filesize"] == 10
    assert body["allowed_filetypes"] == ["image/*", ".pdf"]

    for invalid in (0, 101):
        response = create(
            api_client, token, page, {"type": "input_file", "max_filesize": invalid}
        )
        assert response.status_code == HTTP_400_BAD_REQUEST


@pytest.mark.parametrize(
    "content_type,allowed,expected",
    [
        ("image/png", [], True),
        ("image/png", ["png"], True),
        ("image/png", [".PNG"], True),
        ("image/png", ["jpg"], False),
        ("image/jpeg", ["jpg"], True),
        ("image/jpeg", [".jpeg"], True),
        ("image/jpg", ["image/jpeg"], True),
        ("image/jpeg", ["image/jpg"], True),
        ("image/gif", ["image/*"], True),
        ("application/pdf", ["image/*"], False),
        ("application/pdf", ["application/pdf"], True),
        ("application/pdf", ["Application/PDF"], True),
        ("application/pdf", ["image/*", "pdf"], True),
        ("text/plain", ["application/pdf"], False),
    ],
)
def test_is_allowed_content_type(content_type, allowed, expected):
    assert is_allowed_content_type(content_type, allowed) is expected


def file_context(files):
    return SimpleNamespace(request=SimpleNamespace(FILES=files))


def make_element(**kwargs):
    return FileInputElement(
        required=kwargs.pop("required", False),
        multiple=kwargs.pop("multiple", False),
        max_filesize=kwargs.pop("max_filesize", 1),
        allowed_filetypes=kwargs.pop("allowed_filetypes", []),
    )


def placeholder(key="k1", name="a.png"):
    return {"__file__": True, "file": key, "name": name}


def test_file_input_is_valid_uploaded_file():
    upload = SimpleUploadedFile("a.png", b"abc", content_type="image/png")
    result = FileInputElementType().is_valid(
        make_element(allowed_filetypes=["image/*"]),
        placeholder(),
        file_context({"k1": upload}),
    )
    assert result["file"] is upload
    assert result["content_type"] == "image/png"


def test_file_input_existing_file_passes_through():
    value = {"name": "x.pdf", "url": "http://localhost/x.pdf"}
    assert (
        FileInputElementType().is_valid(make_element(), value, file_context({}))
        == value
    )


def test_file_input_errors():
    element_type = FileInputElementType()
    upload = SimpleUploadedFile("a.png", b"abc", content_type="image/png")

    with pytest.raises(TypeError, match="The file a.png type is not allowed."):
        element_type.is_valid(
            make_element(allowed_filetypes=["application/pdf"]),
            placeholder(),
            file_context({"k1": upload}),
        )

    big = SimpleUploadedFile("b.png", b"x" * (1024 * 1024 + 1), "image/png")
    with pytest.raises(ValueError, match="The file unnamed is too large. Max 1MB"):
        element_type.is_valid(
            make_element(), placeholder(name=""), file_context({"k1": big})
        )

    with pytest.raises(ValueError, match="was not uploaded"):
        element_type.is_valid(make_element(), placeholder(), file_context({}))

    with pytest.raises(ValueError, match="required"):
        element_type.is_valid(make_element(required=True), None, file_context({}))
    assert (
        element_type.is_valid(make_element(required=False), None, file_context({}))
        is None
    )


def test_file_input_multiple():
    element_type = FileInputElementType()
    files = {
        "k1": SimpleUploadedFile("a.png", b"a", content_type="image/png"),
        "k2": SimpleUploadedFile("b.png", b"b", content_type="image/png"),
    }
    result = element_type.is_valid(
        make_element(multiple=True),
        [placeholder("k1", "a.png"), placeholder("k2", "b.png")],
        file_context(files),
    )
    assert [r["file"].name for r in result] == ["a.png", "b.png"]
    assert (
        element_type.is_valid(make_element(multiple=True), None, file_context({}))
        is None
    )
    with pytest.raises(TypeError):
        element_type.is_valid(make_element(multiple=True), "x", file_context({}))


def test_file_input_default_files():
    element_type = FileInputElementType()
    assert element_type.get_default_files(
        None, "", ["http://x/a%20b.png?x=1", "http://x/c.pdf"]
    ) == [
        {"name": "a b.png", "url": "http://x/a%20b.png?x=1"},
        {"name": "c.pdf", "url": "http://x/c.pdf"},
    ]
    with pytest.raises(ValueError):
        element_type.get_default_files(None, ["only one"], ["u1", "u2"])
