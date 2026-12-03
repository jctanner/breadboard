"""envguard: check .env files against a schema."""

from envguard.checker import Finding, check
from envguard.parser import EnvEntry, ParseError, parse
from envguard.schema import Schema, SchemaError, load_schema

__all__ = [
    "EnvEntry",
    "Finding",
    "ParseError",
    "Schema",
    "SchemaError",
    "check",
    "load_schema",
    "parse",
]
__version__ = "0.4.2"
