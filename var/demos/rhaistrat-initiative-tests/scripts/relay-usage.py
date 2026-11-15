#!/usr/bin/env python3
"""Host-side: model usage and API-equivalent cost of the tests' relay project.

  scripts/relay-usage.py [--from ISO] [--to ISO]

Sums the relay telemetry of project rhaistrat-initiative-tests (every model
call the tests make is billed there) between two times, per resolved model,
and prices it at API-equivalent per-million rates (the same Opus rates as
.ledger/notes/s1-hardening-scheduled-opus-20261015.md, for comparison). This
is not an invoice: the upstream is a Vertex service account.

Reads the relay admin key from the model-relay-admin Secret with kubectl, and
never prints it. Run from anywhere with cluster access.
"""

import argparse
import base64
import json
import ssl
import subprocess
import urllib.parse
import urllib.request

ADMIN_URL = "https://relay.local/api/private/v1"
PROJECT = "rhaistrat-initiative-tests"
# $ per million tokens: input, cache write, cache read, output.
RATES = {"opus": (5.0, 6.25, 0.50, 25.0), "sonnet": (3.0, 3.75, 0.30, 15.0), "haiku": (1.0, 1.25, 0.10, 5.0)}


def admin_key():
    raw = subprocess.run(["kubectl", "-n", "ai-pipeline", "get", "secret", "model-relay-admin", "-o",
                          "jsonpath={.data.admin-api-key}"], capture_output=True, text=True, check=True).stdout
    return base64.b64decode(raw).decode().strip()


def rows(params):
    ctx = ssl._create_unverified_context()
    token, cursor = admin_key(), None
    while True:
        query = {**params, "limit": "500", **({"cursor": str(cursor)} if cursor else {})}
        req = urllib.request.Request(f"{ADMIN_URL}/projects/{PROJECT}/telemetry/requests?{urllib.parse.urlencode(query)}",
                                     headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(req, context=ctx, timeout=60) as resp:
            page = json.loads(resp.read())
        items = page if isinstance(page, list) else page.get("items", [])
        yield from items
        cursor = None if isinstance(page, list) else page.get("next_cursor")
        if not cursor or not items:
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from", dest="start")
    parser.add_argument("--to", dest="end")
    args = parser.parse_args()
    params = {k: v for k, v in (("from", args.start), ("to", args.end)) if v}
    totals = {}
    for row in rows(params):
        model = row.get("resolved_model") or row.get("requested_model") or "?"
        usage = row.get("usage") or {}
        t = totals.setdefault(model, [0, 0, 0, 0, 0])
        t[0] += 1
        t[1] += usage.get("input_tokens") or 0
        t[2] += usage.get("cache_creation_input_tokens") or 0
        t[3] += usage.get("cache_read_input_tokens") or 0
        t[4] += usage.get("output_tokens") or 0
    grand = 0.0
    for model, (n, inp, write, read, out) in sorted(totals.items()):
        rate = next((r for family, r in RATES.items() if family in model), RATES["opus"])
        cost = (inp * rate[0] + write * rate[1] + read * rate[2] + out * rate[3]) / 1e6
        grand += cost
        print(f"{model}: {n} calls; input {inp}, cache write {write}, cache read {read}, output {out}; ${cost:.2f}")
    print(f"total: ${grand:.2f} API-equivalent ({params or 'all time'})")


if __name__ == "__main__":
    main()
