"""Check parsed entries against a schema."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlparse

from envguard.parser import EnvEntry
from envguard.schema import Schema, VarSpec

_TRUE = {"1", "true", "yes", "on"}
_FALSE = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Finding:
    key: str
    message: str
    line_no: int | None = None
    level: str = "error"

    def __str__(self) -> str:
        where = f"line {self.line_no}: " if self.line_no else ""
        return f"{self.level}: {where}{self.key}: {self.message}"


def check(entries: list[EnvEntry], schema: Schema) -> list[Finding]:
    findings: list[Finding] = []
    seen: dict[str, EnvEntry] = {}
    for entry in entries:
        if entry.key in seen:
            findings.append(Finding(entry.key, f"duplicate; first set on line {seen[entry.key].line_no}",
                                    entry.line_no, "warning"))
        seen[entry.key] = entry

    for name, spec in schema.vars.items():
        entry = seen.get(name)
        if entry is None:
            if spec.required and spec.default is None:
                findings.append(Finding(name, "required but not set"))
            continue
        findings.extend(_check_value(entry, spec))

    if not schema.allow_unknown:
        for name, entry in seen.items():
            if name not in schema.vars:
                findings.append(Finding(name, "not in schema", entry.line_no, "warning"))
    return findings


def _check_value(entry: EnvEntry, spec: VarSpec) -> list[Finding]:
    value, out = entry.value, []

    def fail(message: str) -> None:
        out.append(Finding(entry.key, message, entry.line_no))

    if spec.required and value == "":
        fail("required but empty")
        return out
    if spec.type == "int":
        try:
            int(value)
        except ValueError:
            fail(f"expected an integer, got {_show(value, spec)}")
    elif spec.type == "bool":
        if value.lower() not in _TRUE | _FALSE:
            fail(f"expected a boolean, got {_show(value, spec)}")
    elif spec.type == "url":
        parsed = urlparse(value)
        if not parsed.scheme or not parsed.netloc:
            fail(f"expected a URL, got {_show(value, spec)}")
    elif spec.type == "enum":
        if value not in spec.values:
            fail(f"expected one of {', '.join(spec.values)}, got {_show(value, spec)}")
    if spec.min_length is not None and len(value) < spec.min_length:
        fail(f"must be at least {spec.min_length} characters, got {len(value)}")
    if spec.pattern is not None and not spec.pattern.fullmatch(value):
        fail(f"does not match pattern {spec.pattern.pattern!r}")
    return out


def _show(value: str, spec: VarSpec) -> str:
    return "<redacted>" if spec.secret else repr(value)
