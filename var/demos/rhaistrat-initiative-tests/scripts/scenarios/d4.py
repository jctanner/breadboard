"""D4: one RFE created and pushed at PR #100 and at its base: the same effects.

Two identical RHAIRFE seeds. One goes through run-strat.sh strat-single
(STRAT_TYPE empty, rfe-strategy) at pr-100 (e4fca89), the other at pr-100-base
(15b93ac), both with the stub claude and the fixture producer. Initiative
support must not change the RFE flow, so the two must show the same Jira
effects once keys, ids, timestamps and the per-clone digest label are left
out:
  - the RFE's labels;
  - the Feature cloned into RHAISTRAT: issue type, summary, labels, and its
    Cloners link back to the RFE;
  - the Feature's description: the strategy (rfe-strategy pushes it there,
    not as an attachment), compared after replacing keys;
  - attachments (by name pattern) and comment count on both tickets.
Both runs must also pass validation and release their locks.
"""

import json
import re

from strat_runs import check_locks, run_strat, seed_rfe

BASE_REF = "15b93ac0e5ddb842dbd5ab3bbb89d1b4229d1188"  # pr-100-base, vars.yaml sources
KEY = re.compile(r"\b(RHAIRFE|RHAISTRAT)-\d+\b")


def clone_of(ctx, rfe):
    r = ctx.jira.request("GET", f"/rest/api/3/issue/{rfe}?fields=issuelinks")
    for link in r.json["fields"].get("issuelinks") or []:
        if link.get("type", {}).get("name") == "Cloners":
            other = link.get("inwardIssue") or link.get("outwardIssue")
            if other and other["key"].startswith("RHAISTRAT-"):
                return other["key"]
    return None


def effects(ctx, rfe):
    """Comparable effects of one run, with keys and volatile fields removed."""
    def norm(value):
        return KEY.sub(lambda m: f"{m.group(1)}-N", json.dumps(value, sort_keys=True))

    def ticket(key):
        f = ctx.jira.request("GET", f"/rest/api/3/issue/{key}?fields=issuetype,summary,labels,description,"
                                    "attachment,comment,issuelinks").json["fields"]
        return {"type": f["issuetype"]["name"], "summary": norm(f["summary"]),
                "labels": sorted(x for x in f["labels"] if not x.startswith("strat-creator-clone-")),
                "clone_digest_label": any(x.startswith("strat-creator-clone-") for x in f["labels"]),
                "attachments": sorted(norm(a["filename"]) for a in f.get("attachment") or []),
                "comments": len((f.get("comment") or {}).get("comments", [])),
                "links": sorted(link.get("type", {}).get("name") for link in f.get("issuelinks") or []),
                "description": norm(f.get("description"))}

    feature = clone_of(ctx, rfe)
    return {"rfe": ticket(rfe), "feature": ticket(feature) if feature else None}, feature


def run(ctx):
    head = seed_rfe(ctx, "D4 RFE for the strategy flow")
    base = seed_rfe(ctx, "D4 RFE for the strategy flow")
    ctx.info(f"seeded {head} (pr-100) and {base} (pr-100-base)")

    results = {}
    for label, key, env in (("pr-100", head, {}), ("pr-100-base", base, {"STRAT_CREATOR_REF": BASE_REF})):
        run = run_strat(ctx, f"d4-{label}", key, strat_type="", env=env)
        ctx.check(f"D4 {label}: run status 0 with a passing validation",
                  run.rc == 0 and run.summary.get("validate_rc") == 0, f"rc {run.rc}; summary {run.summary}")
        check_locks(ctx, run)
        results[label], feature = effects(ctx, key)
        ctx.check(f"D4 {label}: the RFE was cloned into a RHAISTRAT Feature",
                  feature is not None and results[label]["feature"]["type"] == "Feature", f"clone {feature}")
        ctx.info(f"D4 {label}: {json.dumps(results[label], sort_keys=True)[:600]}")

    head_fx, base_fx = results["pr-100"], results["pr-100-base"]
    for side in ("rfe", "feature"):
        for part in ("type", "summary", "labels", "clone_digest_label", "attachments", "comments", "links",
                     "description"):
            a = (head_fx.get(side) or {}).get(part)
            b = (base_fx.get(side) or {}).get(part)
            ctx.check(f"D4 {side} {part}: the same at pr-100 and pr-100-base", a == b,
                      "" if a == b else f"pr-100 {str(a)[:150]} | base {str(b)[:150]}")
