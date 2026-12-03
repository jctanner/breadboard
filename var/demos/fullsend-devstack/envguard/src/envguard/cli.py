"""Command-line interface: `envguard check .env --schema envguard.toml`."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from envguard import __version__
from envguard.checker import check
from envguard.parser import ParseError, parse
from envguard.schema import SchemaError, load_schema

EXIT_OK, EXIT_FINDINGS, EXIT_USAGE = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="envguard", description=__doc__)
    parser.add_argument("--version", action="version", version=f"envguard {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("check", help="check a .env file against a schema")
    run.add_argument("env_file", type=Path)
    run.add_argument("--schema", type=Path, default=Path("envguard.toml"))
    run.add_argument("--format", choices=("text", "json"), default="text")
    run.add_argument("--strict", action="store_true", help="treat warnings as errors")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        schema = load_schema(args.schema)
        entries = parse(args.env_file.read_text(encoding="utf-8"))
    except (OSError, SchemaError, ParseError) as exc:
        print(f"envguard: {exc}", file=sys.stderr)
        return EXIT_USAGE

    findings = check(entries, schema)
    if args.format == "json":
        print(json.dumps([f.__dict__ for f in findings], indent=2))
    else:
        for finding in findings:
            print(finding)
        if not findings:
            print(f"{args.env_file}: {len(entries)} variables, all valid")

    failing = [f for f in findings if f.level == "error" or args.strict]
    return EXIT_FINDINGS if failing else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
