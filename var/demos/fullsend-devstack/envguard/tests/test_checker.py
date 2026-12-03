import pytest

from envguard.checker import check
from envguard.parser import parse
from envguard.schema import SchemaError, schema_from_dict

SCHEMA = schema_from_dict({
    "vars": {
        "DATABASE_URL": {"type": "url", "required": True},
        "PORT": {"type": "int", "default": 8080},
        "DEBUG": {"type": "bool"},
        "LOG_LEVEL": {"type": "enum", "values": ["debug", "info", "warning", "error"]},
        "SESSION_SECRET": {"type": "str", "min_length": 16, "secret": True},
        "REGION": {"type": "str", "pattern": "[a-z]{2}-[a-z]+-[0-9]"},
    }
})


def messages(text, schema=SCHEMA):
    return [str(f) for f in check(parse(text), schema)]


def test_valid_file_has_no_findings():
    text = (
        "DATABASE_URL=postgres://app@db:5432/app\n"
        "PORT=8080\nDEBUG=off\nLOG_LEVEL=info\n"
        "SESSION_SECRET=0123456789abcdef\nREGION=eu-west-1\n"
    )
    assert messages(text) == []


def test_missing_required_variable():
    assert messages("PORT=1") == ["error: DATABASE_URL: required but not set"]


def test_type_errors():
    text = "DATABASE_URL=not-a-url\nPORT=eighty\nDEBUG=maybe\nLOG_LEVEL=loud\n"
    found = messages(text)
    assert "error: line 1: DATABASE_URL: expected a URL, got 'not-a-url'" in found
    assert "error: line 2: PORT: expected an integer, got 'eighty'" in found
    assert "error: line 3: DEBUG: expected a boolean, got 'maybe'" in found
    assert any("LOG_LEVEL: expected one of debug, info" in m for m in found)


def test_secret_values_are_redacted_and_length_checked():
    found = messages("DATABASE_URL=https://x.example\nSESSION_SECRET=short\n")
    assert found == ["error: line 2: SESSION_SECRET: must be at least 16 characters, got 5"]


def test_pattern():
    found = messages("DATABASE_URL=https://x.example\nREGION=Europe\n")
    assert found == ["error: line 2: REGION: does not match pattern '[a-z]{2}-[a-z]+-[0-9]'"]


def test_unknown_and_duplicate_keys_are_warnings():
    found = messages("DATABASE_URL=https://x.example\nEXTRA=1\nPORT=1\nPORT=2\n")
    assert "warning: line 4: PORT: duplicate; first set on line 3" in found
    assert "warning: line 2: EXTRA: not in schema" in found


def test_allow_unknown():
    schema = schema_from_dict({"allow_unknown": True, "vars": {}})
    assert messages("ANYTHING=1", schema) == []


@pytest.mark.parametrize("bad", [
    {"vars": {"A": {"type": "float"}}},
    {"vars": {"A": {"type": "enum"}}},
    {"vars": {"A": {"pattern": "("}}},
    {"vars": {"A": "str"}},
])
def test_invalid_schema(bad):
    with pytest.raises(SchemaError):
        schema_from_dict(bad)
