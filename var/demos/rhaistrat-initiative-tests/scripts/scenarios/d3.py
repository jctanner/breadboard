"""D3: one Initiative, created and pushed (no model), with an idempotence repeat.

Runs run-strat.sh strat-single (STRAT_TYPE=initiative-strategy) with the stub
claude and the fixture producer (strat_runs.py), on one seeded Initiative.
The Initiative is seeded with strat-creator-auto-created so validation can
pass; without it validation fails on P-15 alone, which R1 pins.

Asserts on Jira:
  - the newest {key}-strategy.md attachment (here the only one) has the Strategy and
    Staff Engineer / SME Input sections and no [DRAFT];
  - labels are the descriptor's: strat-creator-auto-refined and
    strat-creator-rubric-pass added, the intake label kept, no lock labels;
  - the description and summary are byte-identical to the seed, and the
    request audit shows no PUT that sets either field;
  - repeat: a second run on the state the first left is skipped (exit 78 ->
    run status 0) and changes nothing: the same attachments, content hashes,
    labels, links and comments, and no Jira writes at all.
"""

import hashlib
import json

from strat_runs import check_locks, run_strat, seed_initiative


def snapshot(ctx, key):
    """The ticket's comparable state; ids and timestamps are left out."""
    r = ctx.jira.request("GET", f"/rest/api/3/issue/{key}?fields=summary,description,labels,attachment,comment,issuelinks")
    fields = r.json["fields"]
    attachments = []
    for a in sorted(fields.get("attachment") or [], key=lambda a: (a["created"], a["id"])):
        body = ctx.jira.request("GET", a["content"]).body
        attachments.append({"filename": a["filename"], "sha256": hashlib.sha256(body).hexdigest(),
                            "id": a["id"], "text": body.decode("utf-8", "replace")})
    comments = [c.get("body") for c in (fields.get("comment") or {}).get("comments", [])]
    return {"summary": fields["summary"], "description": fields["description"], "labels": sorted(fields["labels"]),
            "attachments": attachments, "comments": comments,
            "links": sorted(json.dumps(link.get("type", {}).get("name")) for link in fields.get("issuelinks") or [])}


def field_puts(entries, key):
    """Audit entries that PUT the issue's description or summary."""
    hits = []
    for e in entries:
        if e["method"] == "PUT" and e["path"].endswith(f"/issue/{key}"):
            body = (e.get("body") or "")
            if '"description"' in body or '"summary"' in body:
                hits.append(e)
    return hits


def run(ctx):
    key = seed_initiative(ctx, "D3 single Initiative", labels=["strat-creator-auto-created"])
    before = snapshot(ctx, key)
    ctx.info(f"seeded {key}")

    mark = ctx.audit_mark()
    first = run_strat(ctx, "d3-first", key)
    writes = ctx.writes_since(mark)
    after = snapshot(ctx, key)
    ctx.check("D3 run status 0 with a passing validation", first.rc == 0 and first.summary.get("validate_rc") == 0,
              f"rc {first.rc}; summary {first.summary}")
    check_locks(ctx, first)

    strategies = [a for a in after["attachments"] if a["filename"] == f"{key}-strategy.md"]
    # The review publication attaches {key}-review.md after the push, so the
    # strategy is the newest *strategy* attachment, not the newest overall.
    ctx.check("D3 exactly one strategy attachment, the run's", len(strategies) == 1,
              f"attachments {[a['filename'] for a in after['attachments']]}")
    text = strategies[-1]["text"] if strategies else ""
    ctx.check("D3 the strategy has its Strategy and SME sections",
              "## Strategy" in text and "## Staff Engineer / SME Input" in text)
    ctx.check("D3 the strategy carries no [DRAFT] marker", "[DRAFT]" not in text)
    ctx.check("D3 labels: auto-refined and rubric-pass added, intake kept, no lock labels",
              {"strat-creator-auto-refined", "strat-creator-rubric-pass", "initiative-autofix-rubric-pass"}
              <= set(after["labels"]) and not any(label.startswith(("strat-creator-processing", "strat-creator-owner-"))
                                                   for label in after["labels"]), f"labels {after['labels']}")
    ctx.check("D3 summary unchanged", after["summary"] == before["summary"])
    ctx.check("D3 description byte-identical",
              json.dumps(after["description"], sort_keys=True) == json.dumps(before["description"], sort_keys=True))
    ctx.check("D3 no PUT sets the description or summary", not field_puts(writes, key),
              ctx.describe(field_puts(writes, key)))
    ctx.info(f"D3 first run wrote: {ctx.describe(writes)}")

    # --- Idempotence repeat on the state the first run left ----------------------
    mark = ctx.audit_mark()
    second = run_strat(ctx, "d3-repeat", key)
    repeat_writes = ctx.writes_since(mark)
    again = snapshot(ctx, key)
    ctx.check("D3 repeat: skipped by preparation (run status 0)",
              second.rc == 0 and second.summary.get("pre_skipped") in (True, "true", 1),
              f"rc {second.rc}; summary {second.summary}")
    for part in ("labels", "attachments", "comments", "links", "description", "summary"):
        ctx.check(f"D3 repeat: {part} unchanged", again[part] == after[part])
    ctx.check("D3 repeat: no Jira writes", not repeat_writes, ctx.describe(repeat_writes))
