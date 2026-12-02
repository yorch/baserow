import re

import pytest

from baserow.contrib.workspace_automation.scanner.pattern import (
    TOKEN_ANY,
    TOKEN_DIGIT,
    TOKEN_LETTER,
    TOKEN_LITERAL,
    get_pattern_index_query,
    get_pattern_prefix,
    get_values_index_query,
    has_special_characters,
    parse_pattern,
    pattern_to_regex,
    values_to_regex,
)


def matches(pattern, text, whole_words=True):
    regex = pattern_to_regex(pattern, whole_words)
    match = re.search(regex, text, re.IGNORECASE | re.DOTALL)
    return match.group(0) if match else None


def test_parse_pattern_tokens():
    kinds = [token.kind for token in parse_pattern("ADX-")]
    assert kinds == [TOKEN_LETTER, TOKEN_DIGIT, TOKEN_ANY, TOKEN_LITERAL]


def test_parse_pattern_escapes():
    tokens = parse_pattern("\\A\\D\\X\\-\\\\")
    assert [(t.kind, t.char) for t in tokens] == [
        (TOKEN_LITERAL, "A"),
        (TOKEN_LITERAL, "D"),
        (TOKEN_LITERAL, "X"),
        (TOKEN_LITERAL, "-"),
        (TOKEN_LITERAL, "\\"),
    ]
    # A backslash at the very end is a literal backslash.
    assert parse_pattern("A\\")[-1].char == "\\"


def test_dutch_iban_pattern():
    pattern = "\\N\\LDDAAAADDDDDDDDDD"
    assert matches(pattern, "My IBAN is NL91ABNA0417164300.") == "NL91ABNA0417164300"
    assert matches(pattern, "nl91abna0417164300") == "nl91abna0417164300"
    assert matches(pattern, "NL91ABNA041716430") is None
    assert matches(pattern, "DE91ABNA0417164300") is None


def test_wildcards_are_exact():
    assert matches("DDD", "ab 123 cd") == "123"
    assert matches("DDD", "ab 12a cd") is None
    assert matches("AA", "x ab y") == "ab"
    assert matches("AA", "x a1 y") is None
    assert matches("AXA", "a-b") == "a-b"
    assert matches("\\A\\D\\X", "ADX") == "ADX"
    assert matches("\\A\\D\\X", "A1b") is None


def test_literals_and_punctuation():
    assert matches("DD.DD", "x 12.34 y") == "12.34"
    assert matches("DD.DD", "x 12a34 y") is None
    assert matches("AA-DDDD", "ref AB-1234 ok") == "AB-1234"
    assert matches("D+D", "1+2") == "1+2"
    assert matches("\\(DD\\)", "call (12)") == "(12)"


def test_whole_words_boundaries():
    assert matches("DDD", "12345") is None
    assert matches("DDD", "12345", whole_words=False) == "123"
    assert matches("DDD", "abc123def") is None
    assert matches("DDD", "abc 123 def") == "123"
    # An underscore is part of a word.
    assert matches("DDD", "a_123") is None
    assert matches("DDD", "a-123") == "123"


def test_case_insensitive():
    assert matches("abc", "xx ABC yy") == "ABC"


def test_regex_has_no_capturing_groups():
    assert re.compile(pattern_to_regex("ADX\\.", True)).groups == 0
    assert re.compile(values_to_regex(["a b", "c.d"], True)).groups == 0


def test_values_to_regex():
    regex = values_to_regex(["John Doe", "a.b", "x+y"])
    search = lambda text: re.search(regex, text, re.IGNORECASE)  # noqa: E731
    assert search("Hello john doe!")
    assert search("a.b")
    assert not search("aXb")
    assert search("x+y")
    assert not search("johndoe")
    assert not search("Johnny John Doeson")
    substring = values_to_regex(["doe"], whole_words=False)
    assert re.search(substring, "Johndoeson", re.IGNORECASE)
    assert values_to_regex([""]) == ""


@pytest.mark.parametrize(
    "pattern,expected",
    [
        ("DDD", False),
        ("AA-DD", True),
        ("\\N\\LDD", False),
        ("DD\\.DD", True),
        ("\\-", True),
        ("A B", True),
    ],
)
def test_has_special_characters(pattern, expected):
    assert has_special_characters(pattern) is expected


def test_pattern_prefix_and_index_query():
    assert get_pattern_prefix("\\N\\LDDAAAA") == "NL"
    assert get_pattern_prefix("AB") == ""
    assert get_pattern_prefix("ref-DDD") == "ref"
    assert get_pattern_prefix("ID-DDD") == "I"
    assert get_pattern_prefix("DDID") == ""

    assert get_pattern_index_query("\\N\\LDD", whole_words=True) == "$$NL$$:*"
    # Without whole words the match can start in the middle of a word.
    assert get_pattern_index_query("\\N\\LDD", whole_words=False) is None
    assert get_pattern_index_query("DDNL", whole_words=True) is None


def test_values_index_query():
    assert get_values_index_query(["John Doe"]) == "($$John$$ <-> $$Doe$$:*)"
    assert get_values_index_query(["a", "b"]) == "($$a$$:*) | ($$b$$:*)"
    # A value without words can't be looked up in the index.
    assert get_values_index_query(["a", "..."]) is None
    assert get_values_index_query([]) is None
