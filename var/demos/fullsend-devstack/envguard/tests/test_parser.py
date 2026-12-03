import pytest

from envguard.parser import ParseError, parse


def values(text):
    return {e.key: e.value for e in parse(text)}


def test_plain_assignment():
    assert values("PORT=8080\n") == {"PORT": "8080"}


def test_blank_lines_and_comments_are_skipped():
    text = "\n# a comment\n   # indented comment\nDEBUG=false\n"
    assert values(text) == {"DEBUG": "false"}


def test_export_prefix():
    assert values("export LOG_LEVEL=info") == {"LOG_LEVEL": "info"}


def test_double_and_single_quotes_are_removed():
    assert values('A="hello world"\nB=\'x y\'') == {"A": "hello world", "B": "x y"}


def test_inline_comment_after_unquoted_value():
    assert values("PORT=8080  # default port") == {"PORT": "8080"}


def test_inline_comment_after_quoted_value():
    assert values('NAME="api"  # service name') == {"NAME": "api"}


def test_equals_sign_inside_value():
    assert values("TOKEN_SALT=abc=def==") == {"TOKEN_SALT": "abc=def=="}


def test_empty_value():
    assert values("EMPTY=") == {"EMPTY": ""}


def test_line_numbers_are_recorded():
    entries = parse("# header\n\nA=1\nB=2\n")
    assert [(e.key, e.line_no) for e in entries] == [("A", 3), ("B", 4)]


def test_missing_equals_is_an_error():
    with pytest.raises(ParseError, match="line 2"):
        parse("A=1\nNOT_AN_ASSIGNMENT\n")


def test_invalid_key_is_an_error():
    with pytest.raises(ParseError, match="invalid key"):
        parse("9LIVES=1")
