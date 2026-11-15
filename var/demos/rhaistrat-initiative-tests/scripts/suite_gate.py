#!/usr/bin/env python3
"""Gate for workflows/phase2.yaml: fail unless every scenario passed in both passes.

Reads PASS1_FILE and PASS2_FILE, the registered results of the two for_each
loops over run-scenario (JSON, written by the workflow's write_file steps:
they are too big for an environment variable), prints one line per scenario and pass, and exits 1 when
any failed. Each loop step ran with ignore_errors, so a failed scenario is
recorded in its result ("failed": true, "error") instead of stopping the
suite.
"""

import json
import os
import sys


def items(raw):
    data = json.loads(raw)
    if isinstance(data, dict):
        data = data.get("results") or data.get("items") or list(data.values())
    return data if isinstance(data, list) else []


def main():
    failed = []
    for name in ("PASS1", "PASS2"):
        with open(os.environ[f"{name}_FILE"]) as f:
            raw = f.read()
        for result in items(raw):
            label = (result.get("item") or result.get("scenario") or {}) if isinstance(result, dict) else {}
            scenario = label.get("scenario") if isinstance(label, dict) else label
            bad = isinstance(result, dict) and bool(result.get("failed"))
            print(f"{name.lower()} {scenario or '?'}: {'FAILED ' + str(result.get('error', ''))[:200] if bad else 'ok'}")
            if bad:
                failed.append(f"{name.lower()}:{scenario}")
    if failed:
        sys.exit(f"suite: {len(failed)} failed: {', '.join(failed)}")
    print("suite: every scenario passed in both passes")


if __name__ == "__main__":
    main()
