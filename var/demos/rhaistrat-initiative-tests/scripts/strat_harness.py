#!/usr/bin/env python3
"""strat_harness: read one Fullsend harness YAML the way `fullsend run` does.

Where it sits: called only by scripts/run-strat.sh, which reproduces
`fullsend run strat-single|strat-batch` (Fullsend v0.47.1) without the
OpenShell sandbox (phase0/runner-contract.md, sections 1 and 4). Each
subcommand is one small piece of Fullsend's behaviour, cited by its
v0.47.1 source line so a reader can compare:

  copy-runtime SRC DEST      the --fullsend-dir copy of .fullsend/ without
                             ci/, README.md, config.yaml, ... (contract 4.3;
                             strat-creator .fullsend/ci/fullsend-config.py:166-180)
  check-env HARNESS          every ${VAR} in env.runner, env.sandbox,
                             host_files[].src, validation_loop.schema and
                             preflight_check must be *set* (empty is fine);
                             prints Fullsend's message and exits 1 otherwise
                             (internal/harness/harness.go:744-789)
  runner-env HARNESS         the expanded env.runner as NUL-separated
                             NAME=VALUE entries, for `env "${RUNNER_ENV[@]}"`
                             (internal/cli/run.go:1094-1109)
  sandbox-env-lines HARNESS  the env.sandbox export lines for the agent's
                             .env, sorted and single-quote escaped
                             (run.go:3286-3314)
  host-files HARNESS RUNTIME host_files as NUL-separated SRC, DEST, EXPAND
                             triples; SRC is expanded and resolved against
                             the harness directory's parent (the runtime)
  expand-file FILE           the file's text with ${VAR} replaced by the
                             host value, escaped for double quotes
                             (run.go:3714-3738, shellSafeExpandEnv 3783-3802)
  get HARNESS DOTTED.PATH    one scalar value (e.g. validation_loop.preflight_check)
  prescript FILE             parse FULLSEND_PRESCRIPT_OUTPUT: prints
                             "<skipped 0|1>\\t<reason>", exits 3 when the file
                             is malformed (internal/prescript/prescript.go:133-210)
  transcript-error FILE      exits 0 when the stream-json output ends in a
                             result event with is_error true (run.go:2593-2608)
  json KEY=VALUE...          a JSON object; values that look like integers
                             become numbers, true/false become booleans

It reads only; it never writes Jira or the network.
"""

import json
import os
import re
import shutil
import sys
from pathlib import Path

import yaml

ENV_REF = re.compile(r"\$\{([^}]+)\}")  # harness.go:25 envVarRef
VALID_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# The runtime copy leaves out what fullsend-config.py's materialize_runtime ignores.
RUNTIME_IGNORE = ("ci", "__pycache__", ".fullsend-cache", "config.yaml", "lock.yaml", "fullsend.lock",
                  "README.md", "fleet-entry.example.yaml")
PRESCRIPT_KEY = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_-]*$")


def load(path):
    return yaml.safe_load(Path(path).read_text()) or {}


def text(value):
    """A YAML scalar as Fullsend sees it: a string (unquoted 1 is the string 1)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def expand(value):
    """os.Expand with the host environment: ${VAR} -> value, unset -> empty."""
    return ENV_REF.sub(lambda m: os.environ.get(m.group(1), ""), value)


def env_block(harness, name):
    return {k: text(v) for k, v in ((harness.get("env") or {}).get(name) or {}).items()}


def cmd_copy_runtime(src, dest):
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(*RUNTIME_IGNORE))


def cmd_check_env(path):
    harness = load(path)
    missing = {}

    def refs(source, value):
        for name in ENV_REF.findall(text(value)):
            if name not in os.environ:
                missing.setdefault(name, []).append(source)

    for k, v in env_block(harness, "runner").items():
        refs(f"env.runner[{k}]", v)
    for k, v in env_block(harness, "sandbox").items():
        refs(f"env.sandbox[{k}]", v)
    for i, item in enumerate(harness.get("host_files") or []):
        if not item.get("optional"):
            refs(f"host_files[{i}].src", item.get("src"))
    loop = harness.get("validation_loop") or {}
    refs("validation_loop.schema", loop.get("schema"))
    refs("validation_loop.preflight_check", loop.get("preflight_check"))
    if not missing:
        return 0
    lines = sorted(f"{name} is not set (referenced by {', '.join(sorted(src))})" for name, src in missing.items())
    print(f"{len(missing)} unresolved host variable(s):\n    " + "\n    ".join(lines), file=sys.stderr)
    return 1


def cmd_runner_env(path):
    out = sys.stdout.buffer
    for k, v in env_block(load(path), "runner").items():
        out.write(f"{k}={expand(v)}".encode() + b"\0")


def cmd_sandbox_env_lines(path):
    block = {k: expand(v) for k, v in env_block(load(path), "sandbox").items()}
    for k in sorted(block):
        if not VALID_KEY.match(k):
            print(f"WARNING: env.sandbox key {k!r} is not a valid POSIX identifier; skipping", file=sys.stderr)
            continue
        print(f"export {k}='" + block[k].replace("'", "'\\''") + "'")


def cmd_host_files(path, runtime):
    out = sys.stdout.buffer
    for item in load(path).get("host_files") or []:
        src = expand(text(item.get("src")))
        if not src:
            raise SystemExit(f"host_files: src {item.get('src')!r} expanded to empty string")
        # Relative sources resolve against the harness directory's parent, the runtime root
        # (harness.go:647-722 resolves relative paths against the fullsend dir).
        src = src if os.path.isabs(src) else os.path.join(runtime, src)
        for value in (src, text(item.get("dest")), "1" if item.get("expand") else "0"):
            out.write(value.encode() + b"\0")


def cmd_expand_file(path):
    def quoted(m):
        value = os.environ.get(m.group(1), "")
        for a, b in (("\\", "\\\\"), ('"', '\\"'), ("$", "\\$"), ("`", "\\`")):
            value = value.replace(a, b)
        return value
    sys.stdout.write(ENV_REF.sub(quoted, Path(path).read_text()))


def cmd_get(path, dotted):
    value = load(path)
    for part in dotted.split("."):
        value = (value or {}).get(part) if isinstance(value, dict) else None
    print(text(value))


def cmd_prescript(path):
    outputs = {}
    for number, raw in enumerate(Path(path).read_text().splitlines(), 1):
        line = raw.rstrip("\r").strip()
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if not sep or not PRESCRIPT_KEY.match(key) or "<<" in key \
                or (key.lower() in ("skipped", "reason") and key not in ("skipped", "reason")) \
                or any(ord(c) < 32 or ord(c) == 127 for c in value):
            print(f"pre-script output line {number}: {line!r} is malformed", file=sys.stderr)
            return 3
        outputs[key] = value
    skipped = outputs.get("skipped", "false")
    if skipped not in ("true", "false"):
        print(f"pre-script output: skipped must be \"true\" or \"false\", got {skipped!r}", file=sys.stderr)
        return 3
    print(f"{1 if skipped == 'true' else 0}\t{outputs.get('reason', '')}")
    return 0


def cmd_transcript_error(path):
    last = None
    try:
        for line in Path(path).read_text().splitlines():
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if isinstance(event, dict) and event.get("type") == "result":
                last = event
    except OSError:
        return 1
    return 0 if last and last.get("is_error") is True else 1


def cmd_json(*pairs):
    data = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        if re.fullmatch(r"-?\d+", value):
            data[key] = int(value)
        elif value in ("true", "false"):
            data[key] = value == "true"
        else:
            data[key] = value
    print(json.dumps(data, sort_keys=True))


COMMANDS = {"copy-runtime": cmd_copy_runtime, "check-env": cmd_check_env, "runner-env": cmd_runner_env,
            "sandbox-env-lines": cmd_sandbox_env_lines, "host-files": cmd_host_files,
            "expand-file": cmd_expand_file, "get": cmd_get, "prescript": cmd_prescript,
            "transcript-error": cmd_transcript_error, "json": cmd_json}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        raise SystemExit(f"usage: strat_harness.py {'|'.join(COMMANDS)} ...")
    sys.exit(COMMANDS[sys.argv[1]](*sys.argv[2:]) or 0)
