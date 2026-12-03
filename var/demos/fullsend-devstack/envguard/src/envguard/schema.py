"""Load an envguard schema from TOML.

Example:

    [vars.DATABASE_URL]
    type = "url"
    required = true

    [vars.LOG_LEVEL]
    type = "enum"
    values = ["debug", "info", "warning", "error"]
    default = "info"

    [vars.SESSION_SECRET]
    type = "str"
    min_length = 16
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

TYPES = {"str", "int", "bool", "url", "enum"}


class SchemaError(ValueError):
    """The schema file itself is invalid."""


@dataclass(frozen=True)
class VarSpec:
    name: str
    type: str = "str"
    required: bool = False
    default: str | None = None
    values: tuple[str, ...] = ()
    pattern: re.Pattern[str] | None = None
    min_length: int | None = None
    secret: bool = False


@dataclass(frozen=True)
class Schema:
    vars: dict[str, VarSpec] = field(default_factory=dict)
    allow_unknown: bool = False


def load_schema(path: str | Path) -> Schema:
    with open(path, "rb") as handle:
        try:
            data = tomllib.load(handle)
        except tomllib.TOMLDecodeError as exc:
            raise SchemaError(f"{path}: {exc}") from exc
    return schema_from_dict(data)


def schema_from_dict(data: dict) -> Schema:
    specs: dict[str, VarSpec] = {}
    for name, raw in (data.get("vars") or {}).items():
        if not isinstance(raw, dict):
            raise SchemaError(f"vars.{name} must be a table")
        kind = raw.get("type", "str")
        if kind not in TYPES:
            raise SchemaError(f"vars.{name}: unknown type {kind!r}")
        values = tuple(str(v) for v in raw.get("values", ()))
        if kind == "enum" and not values:
            raise SchemaError(f"vars.{name}: enum needs values")
        pattern = raw.get("pattern")
        try:
            compiled = re.compile(pattern) if pattern else None
        except re.error as exc:
            raise SchemaError(f"vars.{name}: bad pattern: {exc}") from exc
        specs[name] = VarSpec(
            name=name,
            type=kind,
            required=bool(raw.get("required", False)),
            default=None if raw.get("default") is None else str(raw["default"]),
            values=values,
            pattern=compiled,
            min_length=raw.get("min_length"),
            secret=bool(raw.get("secret", False)),
        )
    return Schema(vars=specs, allow_unknown=bool(data.get("allow_unknown", False)))
