"""Translate isolated agent-eval-harness output into a Breadboard arm result."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import yaml

from src.dashboard.eval_profiles import get_profile
from src.dashboard.strat_comparison import MAX_ARM_INPUT_BYTES, _number, publish, score_ranges, validate_spec

BACKEND = Path("/usr/local/bin/breadboard-strat-sandbox")
RELAY_URL = "http://model-relay.ai-pipeline.svc.cluster.local:8080"


def relay_environment(environ):
    """Pass only the Relay credential and basic runtime environment to the backend."""
    if environ.get("ANTHROPIC_BASE_URL") != RELAY_URL or not environ.get("ANTHROPIC_API_KEY"):
        raise ValueError("Strat Model Relay credentials are not configured")
    env = {name: environ[name] for name in (
        "PATH", "HOME", "LANG", "LC_ALL", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE",
        "ANTHROPIC_API_KEY", "ANTHROPIC_BASE_URL", "BREADBOARD_STRAT_SANDBOX_IMAGE", "BREADBOARD_EVAL_PROGRESS",
    ) if name in environ}
    # The image installs the OpenShell SDK outside site-packages. Keep its
    # packaged path without forwarding any caller-controlled module paths.
    env["PYTHONPATH"] = "/app:/opt/openshell/python"
    return env


def normalize(request, summary, receipt):
    """Keep only paired measurements and totals, never judge prose or raw traces."""
    validate_spec(request)
    if receipt.get("provenance") != request:
        raise ValueError("Sandbox did not confirm run provenance")
    raw_cases = summary.get("per_case")
    if not isinstance(raw_cases, dict) or set(raw_cases) - set(request["cases"]):
        raise ValueError("Sandbox scored unexpected cases or returned invalid scores")
    profile = get_profile(request.get("profile", "strat"))
    ranges = score_ranges(profile, request)
    cases = {}
    for case, raw in raw_cases.items():
        entry = {"scores": {}, "gates": {}}
        for name in (*ranges, *profile.gates):
            item = raw.get(name)
            if not isinstance(item, dict) or item.get("error") or item.get("unmeasured_scope"):
                continue
            if item.get("skipped"):
                if name in profile.optional:
                    entry.setdefault("skipped", []).append(name)
                continue
            stability = item.get("stability") or {}
            if stability.get("error_count"):
                continue
            value = item.get("value")
            if name in ranges:
                # Sampled scalar judges report a mean as well as their median.
                value = stability.get("mean", value)
                low, high = ranges[name]
                if _number(value) and low <= value <= high:
                    entry["scores"][name] = value
            elif type(value) is bool:
                entry["gates"][name] = value
        cases[case] = entry
    result = {"provenance": request, "cases": cases}
    for field in ("cost_usd", "duration_seconds"):
        value = receipt.get(field)
        if _number(value) and value >= 0:
            result[field] = value
    return result


def run(request_path, output_path, draft=None):
    request = validate_spec(json.loads(request_path.read_text()))
    arm = request.get("arm")
    if (arm not in ("base", "candidate") or
            (request.get("profile") != "standalone" and request.get("target") != request[arm])):
        raise ValueError("Invalid comparison arm")
    if not BACKEND.is_file() or not os.access(BACKEND, os.X_OK):
        raise ValueError("Relay-compatible Strat sandbox backend is not installed")
    env = relay_environment(os.environ)
    # The fixed operator entry point creates the isolated environment. The
    # adapter never executes hooks, prompts or PR-provided commands in this pod.
    if request.get("mode") == "drafts" and draft is None:
        draft = sys.stdin.buffer.read(MAX_ARM_INPUT_BYTES + 1)
    with tempfile.TemporaryDirectory(prefix="strat-arm-") as directory:
        private = Path(directory)
        subprocess.run([str(BACKEND), str(request_path), str(private)], check=True, env=env, input=draft)
        summary = yaml.safe_load((private / "summary.yaml").read_text())
        receipt = json.loads((private / "receipt.json").read_text())
        publish(output_path, normalize(request, summary, receipt))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("result", type=Path)
    args = parser.parse_args()
    try:
        run(args.request, args.result)
    except (OSError, ValueError, TypeError, AttributeError, yaml.YAMLError,
            subprocess.CalledProcessError) as exc:
        # File contents and judge errors can contain private input text.
        if isinstance(exc, ValueError) and str(exc) in {
            "Invalid comparison arm", "Relay-compatible Strat sandbox backend is not installed",
            "Strat Model Relay credentials are not configured",
        }:
            print(f"Strat adapter: {exc}", file=sys.stderr)
        else:
            print(f"Strat adapter failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
