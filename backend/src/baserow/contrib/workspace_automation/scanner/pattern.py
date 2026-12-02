"""
The pattern language of the data scanner and its conversion to regular expressions.

A pattern is a sequence of the following elements. The match is case insensitive.

* `A` matches one ASCII letter.
* `D` matches one digit.
* `X` matches any single character.
* `\\c` matches the character `c` itself. It's needed to match a literal `A`, `D` or
  `X`, or a punctuation character.
* Any other character matches itself.

The regular expressions that are generated work in Python and in PostgreSQL, so the
same expression can be used to test a string or to filter in the database. Word
boundaries are expressed with look arounds on `\\w`, which both dialects support.
"""

from dataclasses import dataclass
from typing import Iterable, List, Optional

from baserow.contrib.database.search.handler import SearchHandler

TOKEN_LETTER = "letter"
TOKEN_DIGIT = "digit"
TOKEN_ANY = "any"
TOKEN_LITERAL = "literal"

# Matches the beginning and the end of a word. The characters of a word are the
# letters, the digits and the underscore.
WORD_START = r"(?<!\w)"
WORD_END = r"(?!\w)"


@dataclass(frozen=True)
class PatternToken:
    kind: str
    char: str = ""

    @property
    def is_alphanumeric_literal(self) -> bool:
        return self.kind == TOKEN_LITERAL and self.char.isalnum()


def parse_pattern(pattern: str) -> List[PatternToken]:
    """
    Splits the pattern in its elements.

    :param pattern: The pattern of the scan.
    :return: The elements of the pattern. A backslash at the very end of the pattern
        is a literal backslash.
    """

    tokens = []
    index = 0
    while index < len(pattern):
        char = pattern[index]
        if char == "\\":
            if index + 1 < len(pattern):
                index += 1
                tokens.append(PatternToken(TOKEN_LITERAL, pattern[index]))
            else:
                tokens.append(PatternToken(TOKEN_LITERAL, "\\"))
        elif char == "A":
            tokens.append(PatternToken(TOKEN_LETTER))
        elif char == "D":
            tokens.append(PatternToken(TOKEN_DIGIT))
        elif char == "X":
            tokens.append(PatternToken(TOKEN_ANY))
        else:
            tokens.append(PatternToken(TOKEN_LITERAL, char))
        index += 1
    return tokens


def escape_literal(char: str) -> str:
    """
    :return: The regex that matches exactly the character. Everything that isn't a
        letter or a digit is escaped with a backslash, which both Python and
        PostgreSQL read as the character itself.
    """

    return char if char.isalnum() else "\\" + char


def _wrap(body: str, whole_words: bool) -> str:
    if whole_words:
        return f"{WORD_START}(?:{body}){WORD_END}"
    return body


def pattern_to_regex(pattern: str, whole_words: bool = True) -> str:
    """
    :param pattern: The pattern of the scan.
    :param whole_words: Whether the match has to start and end at a word boundary.
    :return: A regular expression for Python and PostgreSQL. It has no groups that
        capture, so the matched text is the whole match. It has to be matched case
        insensitively.
    """

    parts = []
    for token in parse_pattern(pattern):
        if token.kind == TOKEN_LETTER:
            parts.append("[A-Za-z]")
        elif token.kind == TOKEN_DIGIT:
            parts.append("[0-9]")
        elif token.kind == TOKEN_ANY:
            parts.append(".")
        else:
            parts.append(escape_literal(token.char))
    return _wrap("".join(parts), whole_words)


def values_to_regex(values: Iterable[str], whole_words: bool = True) -> str:
    """
    :param values: The values to look for. Values with more words are matched as a
        phrase.
    :param whole_words: Whether the match has to start and end at a word boundary.
    :return: A regular expression for Python and PostgreSQL that matches any of the
        values, case insensitively.
    """

    alternatives = [
        "".join(escape_literal(char) for char in value) for value in values if value
    ]
    if not alternatives:
        return ""
    return _wrap("|".join(alternatives), whole_words)


def has_special_characters(pattern: str) -> bool:
    """
    :return: Whether the pattern has a literal that isn't a letter or a digit. The
        search index drops the punctuation, so such a pattern can't be tested on the
        index itself.
    """

    return any(
        token.kind == TOKEN_LITERAL and not token.char.isalnum()
        for token in parse_pattern(pattern)
    )


def get_pattern_prefix(pattern: str) -> str:
    """
    :return: The letters and digits the pattern starts with, which is empty when it
        starts with another element.
    """

    prefix = []
    for token in parse_pattern(pattern):
        if not token.is_alphanumeric_literal:
            break
        prefix.append(token.char)
    return "".join(prefix)


def get_pattern_index_query(pattern: str, whole_words: bool) -> Optional[str]:
    """
    A coarse query for the search index, which has to find every cell the pattern
    matches. The index holds the words of a cell, so a pattern that starts with
    letters or digits and only matches whole words can look for the words that start
    with them. The cells found are tested with the real regular expression.

    :return: The raw tsquery, or `None` when the index can't tell which cells
        can match.
    """

    prefix = get_pattern_prefix(pattern) if whole_words else ""
    if not prefix:
        return None
    return SearchHandler.escape_postgres_query(prefix)


def get_values_index_query(values: Iterable[str]) -> Optional[str]:
    """
    The coarse query of the search index for values that have to be found as whole
    words. A value is searched as a phrase of its words.

    :return: The raw tsquery, or `None` when one of the values has no words, because
        then the index can't tell which cells can match.
    """

    queries = []
    for value in values:
        query = SearchHandler.escape_postgres_query(value)
        if not query:
            return None
        queries.append(f"({query})")
    return " | ".join(queries) or None
