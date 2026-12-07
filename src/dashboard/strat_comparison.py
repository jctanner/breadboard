"""Breadboard's paired evaluation contract, independent of the eval runner."""

import base64
import hashlib
import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

from src.dashboard.eval_profiles import get_profile
from src.dashboard.eval_progress import emit

SHA = re.compile(r"[0-9a-f]{40}")
RUN_ID = re.compile(r"strat-[0-9a-f]{16}")
CASE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,199}")
MAX_DRAFT_BYTES = 64_000
MAX_CASE_BYTES = 32_000
MAX_CRITERIA_BYTES = 8_000
MAX_ARM_INPUT_BYTES = 640_000
CUSTOM_CASE_ID = "custom-case"
CUSTOM_CRITERIA_SCORE = "custom_criteria"
# Compatibility names for existing fixtures and callers.
DRAFT_SKILL = get_profile().skill
DIMENSIONS = tuple(get_profile().score_ranges)
GATES = get_profile().gates


def validate_spec(spec):
    """Validate the immutable pairing contract before submission or execution."""
    key = spec.get("profile", "strat")
    profile = get_profile(key)
    standalone = key == "standalone"
    if standalone:
        if spec.get("mode") != "drafts" or not spec.get("custom_case"):
            raise ValueError("Standalone drafts require a custom test case")
    else:
        for field in ("base", "candidate", *profile.pins):
            if not SHA.fullmatch(str(spec.get(field, ""))):
                raise ValueError(f"{field} must be a full commit SHA")
    if spec.get("mode") == "drafts":
        digests = spec.get("draft_sha256", {})
        if ((not standalone and (spec["base"] != spec["definition"] or spec["candidate"] != spec["definition"]))
                or not isinstance(digests, dict) or set(digests) != {"base", "candidate"}
                or not all(re.fullmatch(r"[a-f0-9]{64}", str(digest)) for digest in digests.values())
                or digests["base"] == digests["candidate"]):
            raise ValueError("Draft comparison requires one checkout and two distinct draft hashes")
    elif spec["base"] == spec["candidate"]:
        raise ValueError("Base and candidate must differ")
    for field in (("skill_model", "judge_model") if standalone else ("skill_model", "subagent_model", "judge_model")):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9@._-]{0,127}", str(spec.get(field, ""))):
            raise ValueError(f"Missing or invalid {field}")
    validate_case_ids(spec.get("cases"))
    custom = spec.get("custom_case")
    if custom is not None and (
        spec.get("mode") != "drafts" or spec["cases"] != [CUSTOM_CASE_ID]
        or not isinstance(custom, dict) or set(custom) != {"sha256", "has_criteria"}
        or not re.fullmatch(r"[a-f0-9]{64}", str(custom["sha256"]))
        or type(custom["has_criteria"]) is not bool
    ):
        raise ValueError("Invalid custom test case")
    if spec.get("config") != profile.config:
        # Keep accepting historical Strat reports, without offering this recipe.
        if key != "strat" or spec.get("config") != "eval/strat-refine-initiative.yaml":
            raise ValueError("Config does not match the eval profile")
    return spec


def validate_case_ids(cases):
    if (not isinstance(cases, list) or not 1 <= len(cases) <= 100
            or not all(isinstance(case, str) and CASE_ID.fullmatch(case) for case in cases)
            or len(cases) != len(set(cases))):
        raise ValueError("Select 1–100 unique test cases")
    return cases


def select_cases(profile, selection=None):
    """Resolve a user selection against the pinned profile, in catalog order."""
    catalog = validate_case_ids(profile.get("case_catalog", profile["cases"]))
    chosen = validate_case_ids(profile["cases"] if selection is None else selection)
    if not set(chosen).issubset(catalog):
        raise ValueError("Select cases from the pinned dataset")
    result = {key: value for key, value in profile.items() if key != "case_catalog"}
    result["cases"] = [case for case in catalog if case in chosen]
    if "case_catalog" in profile:
        result["catalog_size"] = len(catalog)
    return result


def stage_timeouts(spec):
    """Operational deadlines, not estimates. Cases execute serially per arm."""
    count = len(spec["cases"])
    return {
        "workspace": 300 + 300 * count,
        "execute": 200 + (14400 if spec.get("profile") == "epic" else 5400) * count,
        "collect": 300 + 60 * count,
        "score": 600 + 3000 * count,
    }


def job_deadline(spec):
    return 2 * (sum(stage_timeouts(spec).values()) + 2400)


def draft_payload(data):
    if not isinstance(data, dict) or set(data) != {"base", "candidate"}:
        raise ValueError("Enter two distinct non-empty SKILL.md drafts")
    try:
        encoded = {arm: text.encode("utf-8") for arm, text in data.items()
                   if isinstance(text, str) and text.strip() and "\x00" not in text}
    except UnicodeError as exc:
        raise ValueError("Drafts must be valid UTF-8 text") from exc
    if (len(encoded) != 2 or encoded["base"] == encoded["candidate"]
            or any(len(value) > MAX_DRAFT_BYTES for value in encoded.values())):
        raise ValueError("Enter two distinct non-empty drafts, each at most 64,000 UTF-8 bytes")
    return encoded


def draft_digest(payload):
    return hashlib.sha256(payload).hexdigest()


def custom_case_payload(value):
    if not isinstance(value, dict) or set(value) != {"task", "criteria"}:
        raise ValueError("Provide a custom input and optional success criteria")
    task, criteria = value["task"], value["criteria"]
    for text, limit in ((task, MAX_CASE_BYTES), (criteria, MAX_CRITERIA_BYTES)):
        try:
            valid = isinstance(text, str) and "\x00" not in text and len(text.encode("utf-8")) <= limit
        except UnicodeError:
            valid = False
        if not valid:
            raise ValueError("Custom input or criteria is too long or not valid UTF-8")
    if not task.strip():
        raise ValueError("Enter a task or input for the custom case")
    return {"task": task, "criteria": criteria.strip()}


def custom_case_info(value):
    payload = custom_case_payload(value)
    digest = draft_digest(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8"))
    return {"sha256": digest, "has_criteria": bool(payload["criteria"])}


def score_ranges(profile, spec):
    extra = {CUSTOM_CRITERIA_SCORE: (0, 2)} if spec.get("custom_case", {}).get("has_criteria") else {}
    return {**profile.score_ranges, **extra}


def _number(value):
    return type(value) in (float, int) and math.isfinite(value)


def compare(cases, baseline, candidate, profile=None, spec=None):
    """Compare normalized arm results without dropping unmeasured cases."""
    profile = profile or get_profile()
    rows = []
    positive = negative = missing = False
    for case in cases:
        left, right = (arm.get("cases", {}).get(case, {}) for arm in (baseline, candidate))
        deltas, gates, unmeasured = {}, {}, []
        for key, (low, high) in score_ranges(profile, spec or {}).items():
            if key in profile.optional and all(key in arm.get("skipped", []) for arm in (left, right)):
                continue
            a, b = (side.get("scores", {}).get(key) for side in (left, right))
            if not all(_number(v) and low <= v <= high for v in (a, b)):
                unmeasured.append(key)
                continue
            delta = deltas[key] = round(b - a, 6)
            positive |= delta > 0
            negative |= delta < 0
        for key in profile.gates:
            if key in profile.optional and all(key in arm.get("skipped", []) for arm in (left, right)):
                continue
            a, b = (side.get("gates", {}).get(key) for side in (left, right))
            if type(a) is not bool or type(b) is not bool:
                unmeasured.append(key)
                continue
            if a != b:
                gates[key] = "fixed" if b else "regressed"
                positive |= b
                negative |= not b
        missing |= bool(unmeasured)
        rows.append({"case": case, "base": left, "candidate": right,
                     "deltas": deltas, "gate_changes": gates, "unmeasured": unmeasured})
    verdict = ("incomplete" if missing else "mixed" if positive and negative else
               "improved" if positive else "regressed" if negative else "no observed change")
    return {"verdict": verdict, "cases": rows,
            "metrics": {name: {key: arm.get(key) for key in ("cost_usd", "duration_seconds")}
                        for name, arm in (("base", baseline), ("candidate", candidate))}}


def publish(path, payload):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(payload, allow_nan=False))
    temporary.replace(path)


def execute(spec, output, adapter, drafts=None, custom=None, run_id=None):
    """Run two arms sequentially through the operator's isolated runner adapter."""
    validate_spec(spec)
    payloads = draft_payload(drafts) if spec.get("mode") == "drafts" else {}
    if payloads and {arm: draft_digest(body) for arm, body in payloads.items()} != spec["draft_sha256"]:
        raise ValueError("Draft content does not match preview hashes")
    if "custom_case" in spec and custom_case_info(custom) != spec["custom_case"]:
        raise ValueError("Custom case does not match its recorded digest")
    output.mkdir(parents=True, exist_ok=True)
    progress = output / "progress.jsonl"
    emit("worker_started", path=progress)
    if run_id is not None and not RUN_ID.fullmatch(run_id):
        raise ValueError("Invalid comparison ID for Relay telemetry")
    relay_tagged = run_id is not None
    arms, failures = {}, {}
    for arm in ("base", "candidate"):
        arm_dir = output / arm
        arm_dir.mkdir()
        emit("arm_started", arm, progress)
        publish(output / "comparison.json", {"stage": f"running {arm}", "spec": spec,
                                             "relay_tagged": relay_tagged, "failures": failures})
        request = arm_dir / "request.json"
        arm_spec = {**spec, "arm": arm}
        if relay_tagged:
            arm_spec["relay_run_id"] = run_id
        if spec.get("profile") != "standalone":
            arm_spec["target"] = spec[arm]
        publish(request, arm_spec)
        result = arm_dir / "result.json"
        try:
            payload = payloads.get(arm)
            if "custom_case" in spec:
                payload = json.dumps({"draft": drafts[arm], "custom": custom},
                                     ensure_ascii=False).encode("utf-8")
            subprocess.run([adapter, str(request), str(result)], check=True, input=payload,
                           env={**os.environ, "BREADBOARD_EVAL_PROGRESS": str(progress)})
            def reject_constant(value):
                raise ValueError(f"Invalid JSON constant: {value}")

            parsed = json.loads(result.read_text(), parse_constant=reject_constant)
            if not isinstance(parsed, dict) or not isinstance(parsed.get("cases"), dict):
                raise ValueError("invalid result")
            if parsed.get("provenance") != arm_spec:
                raise ValueError("Runner did not confirm the requested pins")
            if any(parsed.get(key) is not None and
                   (not _number(parsed[key]) or parsed[key] < 0)
                   for key in ("cost_usd", "duration_seconds")):
                raise ValueError("Invalid run metrics")
            if set(parsed["cases"]) - set(spec["cases"]):
                raise ValueError("unexpected cases")
            if not all(isinstance(case, dict) and
                       all(isinstance(case.get(key, {}), dict) for key in ("scores", "gates"))
                       for case in parsed["cases"].values()):
                raise ValueError("invalid case results")
            arms[arm] = parsed
            emit("arm_finished", arm, progress)
        except (OSError, ValueError, subprocess.CalledProcessError):
            failures[arm] = "Runner or result ingestion failed. See job progress."
            emit("arm_failed", arm, progress)
    report = compare(spec["cases"], arms.get("base", {}), arms.get("candidate", {}),
                     get_profile(spec.get("profile", "strat")), spec)
    publish(output / "comparison.json", {**report, "stage": "finished", "spec": spec,
                                         "relay_tagged": relay_tagged, "failures": failures})
    emit("report_saved", path=progress)
    return int(report["verdict"] == "incomplete")


if __name__ == "__main__":
    spec = json.loads(os.environ["BREADBOARD_STRAT_REQUEST"])
    drafts = ({arm: base64.b64decode(os.environ.pop(f"BREADBOARD_STRAT_DRAFT_{arm.upper()}"),
                                    validate=True).decode("utf-8")
               for arm in ("base", "candidate")} if spec.get("mode") == "drafts" else None)
    custom = ({field: base64.b64decode(os.environ.pop(f"BREADBOARD_EVAL_CASE_{field.upper()}"),
                                    validate=True).decode("utf-8")
               for field in ("task", "criteria")} if "custom_case" in spec else None)
    sys.exit(execute(spec, Path(sys.argv[1]), sys.argv[2], drafts, custom,
                     run_id=os.environ.get("BREADBOARD_EVAL_RUN_ID")))
