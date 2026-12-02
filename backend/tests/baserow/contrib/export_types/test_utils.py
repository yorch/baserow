from baserow.contrib.export_types.utils import (
    get_unique_name,
    safe_xml_tag_name,
    to_xml,
    to_xml_elem,
)


def test_get_unique_name():
    assert get_unique_name({}, "name") == "name"
    assert get_unique_name({"other": 1}, "name") == "name"
    assert get_unique_name({"name": 1}, "name") == "name_2"
    assert get_unique_name({"name": 1, "name_2": 1}, "name") == "name_3"
    assert get_unique_name({"name": 1, "name 2": 1}, "name", separator=" ") == "name 3"
    assert get_unique_name({"name": 1}, "name", separator="-") == "name-2"
    assert get_unique_name({"name_5": 1}, "name", count=5) == "name_6"


def test_safe_xml_tag_name():
    assert safe_xml_tag_name("Long Text") == "long-text"
    assert safe_xml_tag_name("a  b__c") == "a-b-c"
    assert safe_xml_tag_name("--a--") == "a"
    assert safe_xml_tag_name("naïve ünï") == "naïve-ünï"
    assert safe_xml_tag_name("1st") == "tag-1st"
    assert safe_xml_tag_name("1st", numeric_prefix="field-") == "field-1st"
    assert safe_xml_tag_name("???") == "empty-tag"
    assert safe_xml_tag_name("???", empty_fallback="field-12") == "field-12"
    assert safe_xml_tag_name("") == "empty-tag"
    assert safe_xml_tag_name("<a>&</a>") == "a-a"


def test_to_xml_scalars():
    assert to_xml(True) == "true"
    assert to_xml(False) == "false"
    assert to_xml(1) == "1"
    assert to_xml("a & b < c > d") == "a &amp; b &lt; c &gt; d"
    assert to_xml("") == ""
    # Characters that are illegal in XML are dropped.
    assert to_xml("a\x00b\x0bc\td") == "abc\td"


def test_to_xml_dict_and_list():
    assert to_xml({"url": "x", "label": "y"}) == "<url>x</url><label>y</label>"
    assert to_xml(["a", "b"]) == "<item>a</item><item>b</item>"
    assert to_xml([["a"], []]) == "<item><item>a</item></item><item/>"
    assert to_xml([{"k": True}]) == "<item><k>true</k></item>"
    assert to_xml([]) == ""
    assert to_xml({}) == ""


def test_to_xml_elem():
    assert to_xml_elem("a", "") == "<a/>"
    assert to_xml_elem("a", []) == "<a/>"
    assert to_xml_elem("a", {}) == "<a/>"
    assert to_xml_elem("a", 0) == "<a>0</a>"
    assert to_xml_elem("a", False) == "<a>false</a>"
    assert to_xml_elem("a", "x<") == "<a>x&lt;</a>"
