"""M1: one Initiative, end to end, with the real agent (plan Phase 3).

run-strat.sh strat-single, STRAT_TYPE=initiative-strategy, on one seeded
Initiative, with claude (SCENARIO_AGENT=claude) or the stub (a rehearsal).
The Initiative is seeded with strat-creator-auto-created (P-15) and with no
strategy attachment (F2 stops a run whose attachment already holds SME input);
both are pinned in Phase 2, so here they would only hide the rest of the flow.

Asserts:
  - run status 0, validation passes, the post-script passes, locks released;
  - the strategy attachment {key}-strategy.md exists with its Strategy and
    Staff Engineer / SME Input sections; with claude, the Strategy section is
    real content (not the template), and there is no [DRAFT];
  - a review was published: {key}-review.md and the [Strat Creator] comment;
  - exactly one verdict label, strat-creator-rubric-pass or
    strat-creator-needs-attention (both are legitimate model outcomes; which
    one is recorded), plus strat-creator-auto-refined;
  - the description and summary are byte-identical, and the request audit
    shows no PUT that sets either.
"""

import json

from d3 import field_puts, snapshot
from model_runs import agent, model_run, section
from strat_runs import check_locks, seed_initiative

TEMPLATE_MARKERS = ("<!--", "TODO", "{{")


def run(ctx):
    key = seed_initiative(ctx, "M1 Initiative: self-service model evaluation for platform teams",
                          labels=["strat-creator-auto-created"])
    before = snapshot(ctx, key)
    ctx.info(f"seeded {key}; agent {agent()}; strat-creator {ctx.branch}")

    mark = ctx.audit_mark()
    run = model_run(ctx, "m1", key)
    writes = ctx.writes_since(mark)
    after = snapshot(ctx, key)

    ctx.check("M1 run status 0", run.rc == 0, f"rc {run.rc}; summary {json.dumps(run.summary, sort_keys=True)[:300]}")
    ctx.check("M1 validation passes", run.summary.get("validate_rc") == 0, f"validate_rc {run.summary.get('validate_rc')}")
    ctx.check("M1 post-script passes", run.summary.get("post_rc") == 0, f"post_rc {run.summary.get('post_rc')!r}")
    check_locks(ctx, run)

    strategies = [a for a in after["attachments"] if a["filename"] == f"{key}-strategy.md"]
    text = strategies[-1]["text"] if strategies else ""
    strategy = section(text, "Strategy")
    ctx.check("M1 a strategy attachment exists", bool(strategies),
              f"attachments {[a['filename'] for a in after['attachments']]}")
    ctx.check("M1 the strategy has its Strategy and SME sections",
              "## Strategy" in text and "## Staff Engineer / SME Input" in text)
    ctx.check("M1 no [DRAFT] marker", "[DRAFT]" not in text)
    if agent() == "claude":
        ctx.check("M1 the Strategy section is real content", len(strategy) > 1500
                  and not any(marker in strategy[:200] for marker in TEMPLATE_MARKERS), f"{len(strategy)} chars")
    ctx.info(f"M1 strategy: {len(strategy)} chars; first line {strategy.splitlines()[0][:120] if strategy else ''!r}")

    ctx.check("M1 a review attachment was published",
              any(a["filename"] == f"{key}-review.md" for a in after["attachments"]))
    ctx.check("M1 a [Strat Creator] review comment was posted",
              any("Strat Creator" in json.dumps(c) for c in after["comments"]), f"{len(after['comments'])} comments")
    verdicts = [x for x in after["labels"] if x in ("strat-creator-rubric-pass", "strat-creator-needs-attention")]
    ctx.check("M1 exactly one verdict label", len(verdicts) == 1, f"labels {after['labels']}")
    ctx.info(f"M1 verdict: {verdicts}")
    ctx.check("M1 strat-creator-auto-refined added", "strat-creator-auto-refined" in after["labels"])

    ctx.check("M1 summary unchanged", after["summary"] == before["summary"])
    ctx.check("M1 description byte-identical",
              json.dumps(after["description"], sort_keys=True) == json.dumps(before["description"], sort_keys=True))
    ctx.check("M1 no PUT sets the description or summary", not field_puts(writes, key),
              ctx.describe(field_puts(writes, key)))
    ctx.info(f"M1 writes: {len(writes)}: {ctx.describe(writes)[:500]}")
