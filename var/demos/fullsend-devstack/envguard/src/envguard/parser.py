"""Parse .env files into ordered entries.

Supported syntax, following the common dotenv conventions:

    # full-line comments
    KEY=value
    export KEY=value
    KEY="double quoted"
    KEY='single quoted'
    KEY=value  # inline comment
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ParseError(ValueError):
    """A line that is not a valid .env assignment."""

    def __init__(self, line_no: int, message: str) -> None:
        super().__init__(f"line {line_no}: {message}")
        self.line_no = line_no


@dataclass(frozen=True)
class EnvEntry:
    key: str
    value: str
    line_no: int


def parse(text: str) -> list[EnvEntry]:
    """Parse the text of a .env file.

    Later assignments to the same key are kept; the checker reports them as
    duplicates.
    """
    entries: list[EnvEntry] = []
    for line_no, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].lstrip()
        if "=" not in line:
            raise ParseError(line_no, f"expected KEY=VALUE, got {raw!r}")
        key, value = line.split("=", 1)
        key = key.strip()
        if not _KEY.match(key):
            raise ParseError(line_no, f"invalid key {key!r}")
        entries.append(EnvEntry(key, _parse_value(value), line_no))
    return entries


def _parse_value(value: str) -> str:
    # Drop an inline comment, then any surrounding quotes.
    value = value.split("#", 1)[0].strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
    return value
