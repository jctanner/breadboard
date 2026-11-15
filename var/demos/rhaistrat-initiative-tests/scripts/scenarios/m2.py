"""M2: one RFE, end to end, at PR #100 and at its base, with the real agent.

Two identical RHAIRFE seeds. One runs run-strat.sh strat-single (STRAT_TYPE
empty, rfe-strategy) at this lane's head branch, the other at the lane's base
branch (pr-100-base, or its no-claude-version-pin branch in the compatibility
lane), with claude (SCENARIO_AGENT=claude) or the stub (a rehearsal).

With a model the text differs run to run, so the comparison is structural:
both runs succeed; each RFE is cloned into one RHAISTRAT Feature with a
Cloners link; the RFE's labels and the Feature's non-verdict labels match;
both Features carry a strategy (Strategy and SME sections) in their
description and a published review. Each verdict is recorded.
"""

import json
import re

from d4 import clone_of
from model_runs import agent, base_ref, model_run, section
from strat_runs import check_locks, seed_rfe

VERDICTS = ("strat-creator-rubric-pass", "strat-creator-needs-attention")


def adf_text(node):
    """Plain text of an ADF document (or a string)."""
    if isinstance(node, str):
        return node
    if isinstance(node, dict):
        text = node.get("text", "")
        if node.get("type") == "heading":
            # Keep the level: the strategy's own subsections are deeper
            # headings, and section() ends a section at the next "## ".
            level = (node.get("attrs") or {}).get("level", 2)
            return "#" * level + " " + "".join(adf_text(c) for c in node.get("content", [])) + "\n"
        return text + "".join(adf_text(c) for c in node.get("content", [])) + ("\n" if node.get("type") == "paragraph" else "")
    if isinstance(node, list):
        return "".join(adf_text(c) for c in node)
    return ""


def effects(ctx, rfe):
    feature = clone_of(ctx, rfe)
    rfe_labels = sorted(ctx.labels(rfe))
    if not feature:
        return {"rfe_labels": rfe_labels, "feature": None}
    f = ctx.jira.request("GET", f"/rest/api/3/issue/{feature}?fields=issuetype,labels,description,attachment,comment").json["fields"]
    description = adf_text(f.get("description"))
    return {"rfe_labels": rfe_labels, "feature": feature, "type": f["issuetype"]["name"],
            "labels": sorted(x for x in f["labels"] if x not in VERDICTS and not x.startswith("strat-creator-clone-")),
            "verdicts": [x for x in f["labels"] if x in VERDICTS],
            "strategy_chars": len(section(description, "Strategy")),
            "has_sme": "Staff Engineer / SME Input" in description,
            "review": any(re.fullmatch(r"RHAISTRAT-\d+-review\.md", a["filename"]) for a in f.get("attachment") or []),
            "comments": len((f.get("comment") or {}).get("comments", []))}


def run(ctx):
    base, base_sha = base_ref(ctx)
    head = seed_rfe(ctx, "M2 RFE: guided onboarding for model serving")
    other = seed_rfe(ctx, "M2 RFE: guided onboarding for model serving")
    ctx.info(f"seeded {head} ({ctx.branch}) and {other} ({base} {base_sha[:12]}); agent {agent()}")

    results = {}
    for label, key, ref in ((ctx.branch, head, None), (base, other, base_sha)):
        run = model_run(ctx, f"m2-{'head' if ref is None else 'base'}", key, strat_type="", ref=ref)
        ctx.check(f"M2 {label}: run status 0 with a passing validation",
                  run.rc == 0 and run.summary.get("validate_rc") == 0,
                  f"rc {run.rc}; summary {json.dumps(run.summary, sort_keys=True)[:300]}")
        check_locks(ctx, run)
        fx = results[label] = effects(ctx, key)
        ctx.info(f"M2 {label}: {json.dumps(fx, sort_keys=True)}")
        ctx.check(f"M2 {label}: cloned into one RHAISTRAT Feature", fx.get("type") == "Feature", f"clone {fx.get('feature')}")
        ctx.check(f"M2 {label}: the Feature's description carries the strategy",
                  fx.get("strategy_chars", 0) > (1500 if agent() == "claude" else 0) and fx.get("has_sme"),
                  f"{fx.get('strategy_chars')} chars; SME section {fx.get('has_sme')}")
        ctx.check(f"M2 {label}: a review was published", fx.get("review") and fx.get("comments", 0) >= 1)
        ctx.check(f"M2 {label}: exactly one verdict label", len(fx.get("verdicts") or []) == 1, f"{fx.get('verdicts')}")

    a, b = results[ctx.branch], results[base]
    for part in ("rfe_labels", "type", "labels"):
        ctx.check(f"M2 {part}: the same at {ctx.branch} and {base}", a.get(part) == b.get(part),
                  "" if a.get(part) == b.get(part) else f"{a.get(part)} | {b.get(part)}")
    ctx.info(f"M2 verdicts: {ctx.branch} {a.get('verdicts')}; {base} {b.get('verdicts')}")
