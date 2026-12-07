"""Correlate and project Model Relay records for comparison reports."""

from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode

PROJECTS = {"standalone": "draft-evals", "strat": "strat-evals", "epic": "epic-evals"}
ARMS = ("base", "candidate")
ROLES = ("execution", "judging")
TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_read_input_tokens",
                "cache_creation_input_tokens")


def relay_label(run_id, arm, role):
    if arm not in ARMS or role not in ROLES:
        raise ValueError("Invalid eval Relay role")
    return f"{run_id}.{arm}.{role}"


def role_totals(rows, *, truncated=False):
    tokens = dict.fromkeys(TOKEN_FIELDS, 0)
    measurements = 0
    failed = 0
    models = set()
    upstreams = set()
    for row in rows:
        for field, values in (("resolved_model", models), ("upstream_profile", upstreams)):
            value = row.get(field)
            if isinstance(value, str) and value:
                values.add(value)
        status = row.get("http_status")
        if isinstance(status, int) and status >= 400:
            failed += 1
        usage = row.get("usage")
        if row.get("usage_status") != "complete" or not isinstance(usage, dict):
            continue
        if any(type(usage.get(key)) is not int or usage[key] < 0 for key in TOKEN_FIELDS[:2]):
            continue
        measurements += 1
        for key in TOKEN_FIELDS:
            value = usage.get(key)
            if type(value) is int and value >= 0:
                tokens[key] += value
    return {"requests": len(rows), "measured": measurements, "failed": failed,
            "partial": truncated or measurements < len(rows),
            "tokens": tokens if measurements else None, "models": sorted(models),
            "upstreams": sorted(upstreams)}


def read_telemetry(fetch, run_id, profile):
    project = PROJECTS[profile]

    def read_one(pair):
        arm, role = pair
        label = relay_label(run_id, arm, role)
        rows, cursor = [], None
        for _ in range(20):
            filters = {"run_id": label, "limit": 500}
            if cursor is not None:
                filters["cursor"] = cursor
            page = fetch(f"/api/private/v1/projects/{project}/telemetry/requests?{urlencode(filters)}")
            rows.extend(row for row in page["items"] if row.get("project_id") == project
                        and row.get("run_id") == label and not row.get("synthetic")
                        and row.get("operation") in ("generation", "stream_generation"))
            next_cursor = page.get("next_cursor")
            if next_cursor is None:
                break
            if next_cursor == cursor:
                break
            cursor = next_cursor
        return arm, role, role_totals(rows, truncated=next_cursor is not None)

    pairs = [(arm, role) for arm in ARMS for role in ROLES]
    grouped = {arm: {} for arm in ARMS}
    with ThreadPoolExecutor(max_workers=4) as executor:
        for arm, role, totals in executor.map(read_one, pairs):
            grouped[arm][role] = totals
    return {"project": project, "arms": grouped,
            "correlated": any(row["requests"] for arm in grouped.values() for row in arm.values())}
