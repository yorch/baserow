from typing import Any, Dict, Optional
from xml.sax.saxutils import escape

from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE


def get_unique_name(
    data: Dict[str, Any],
    base: str,
    count: Optional[int] = None,
    separator: str = "_",
) -> str:
    """
    Returns a name based on `base` that is not yet a key of `data`. The base is
    returned untouched if it's free, otherwise a counter starting at 2 is appended
    using the separator (`base_2`, `base_3`, ...).

    :param data: A dict of which the keys are the names that are already taken.
    :param base: The preferred name.
    :param count: The counter to start trying from, `None` tries the bare base first.
    :param separator: The string put between the base and the counter.
    """

    while True:
        name = base if count is None else f"{base}{separator}{count}"
        if name not in data:
            return name
        count = 2 if count is None else count + 1


def safe_xml_tag_name(
    name: str, numeric_prefix: str = "tag-", empty_fallback: str = "empty-tag"
) -> str:
    """
    Converts an arbitrary string into something that can be used as an XML element
    name. Every character that isn't alphanumeric becomes a dash, runs of dashes are
    collapsed and leading/trailing dashes are stripped.

    :param name: The name to sanitise.
    :param numeric_prefix: Prepended when the result starts with a digit.
    :param empty_fallback: Returned when nothing is left after sanitising.
    """

    chars = []
    for char in name:
        char = char if char.isalnum() else "-"
        if char == "-" and chars and chars[-1] == "-":
            continue
        chars.append(char)
    result = "".join(chars).strip("-").lower()
    if not result:
        return empty_fallback
    if result[0].isdigit():
        return f"{numeric_prefix}{result}"
    return result


def to_xml(val: Any) -> str:
    """
    Encodes a python value as the inner XML of an element. Booleans become
    `true`/`false`, dicts child elements keyed by their key, lists a sequence of
    `<item>` elements and everything else its escaped string representation.
    Characters that can't be represented in XML 1.0 are dropped.
    """

    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, dict):
        return "".join(to_xml_elem(key, value) for key, value in val.items())
    if isinstance(val, (list, tuple)):
        return "".join(to_xml_elem("item", value) for value in val)
    return escape(ILLEGAL_CHARACTERS_RE.sub("", str(val)))


def to_xml_elem(key: str, val: Any) -> str:
    """
    Encodes a value as an element, empty values become a self-closing element.
    """

    inner = to_xml(val)
    if inner == "":
        return f"<{key}/>"
    return f"<{key}>{inner}</{key}>"
