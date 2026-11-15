"""D5: skip semantics for Initiatives, per label, in batch and single runs.

Matrix: each blocking label (strat-creator-rubric-pass, -needs-attention,
-processing, -human-sign-off) x strat-creator-auto-refined present or
absent x batch discovery or a single run. Every cell is its own fresh
Initiative labelled initiative-autofix-rubric-pass. Runs are live
(STRAT_DRY_RUN=0) so an acquisition shows as a lock write; every lock is
released afterwards.

Expected (plan, Phase 2 D5):
  - batch discovery leaves out the three skip_labels (rubric-pass,
    needs-attention, processing); a human-sign-off Initiative is discovered
    but its resume point skips it, so it is not acquired;
  - in single runs no blocking label is acquired and nothing is written,
    whatever the resume point;
  - pinned (P-11, expected-fail): rubric-pass *without* auto-refined in a
    single run is acquired and re-created;
  - an Initiative whose only state is a {key}-strategy.md attachment is
    never skipped (acquired, resume point create).
Each cell's exit code, resume point and writes are printed as info.
"""

INTAKE = "initiative-autofix-rubric-pass"
REFINED = "strat-creator-auto-refined"
BLOCKING = ["strat-creator-rubric-pass", "strat-creator-needs-attention", "strat-creator-processing",
            "strat-creator-human-sign-off"]
SKIP_LABELS = BLOCKING[:3]  # config/initiative-settings.yaml skip_labels


def prepare(ctx, run_id, mode, **env):
    rc, text, record, writes, _ = ctx.prepare(run_id, mode, STRAT_TYPE="initiative-strategy", BATCH_SIZE="100", **env)
    return rc, text, record, writes


def cell_name(label, refined, mode):
    return f"{label.removeprefix('strat-creator-')}{' +auto-refined' if refined else ''} ({mode})"


def run(ctx):
    ctx.arch_context()
    cells = {}
    for mode in ("batch", "single"):
        for label in BLOCKING:
            for refined in (False, True):
                labels = [INTAKE, label] + ([REFINED] if refined else [])
                cells[(label, refined, mode)] = ctx.create_issue(
                    "RHAISTRAT", "Initiative", f"D5 {cell_name(label, refined, mode)}", labels=labels)
    attached = {mode: ctx.create_issue("RHAISTRAT", "Initiative", f"D5 attachment only ({mode})", labels=[INTAKE])
                for mode in ("batch", "single")}
    for key in attached.values():
        r = ctx.jira.upload_attachment(key, f"{key}-strategy.md", b"## Strategy\n\nEarlier draft.\n")
        if r.status != 200:
            raise RuntimeError(f"{key}: attachment HTTP {r.status}")
    ctx.info(f"seeded {len(cells) + len(attached)} Initiatives")

    # --- Batch: one discovery over every batch cell ------------------------------
    rc, text, record, writes = prepare(ctx, "d5-batch", "batch")
    discovered = set(record.get("input_keys") or [])
    acquired = set(record.get("acquired_keys") or [])
    points = record.get("resume_points") or {}
    ctx.info(f"batch: exit {rc}; discovered {len(discovered)}, acquired {sorted(acquired)}; {text[-200:]}")
    for (label, refined, mode), key in cells.items():
        if mode != "batch":
            continue
        name = cell_name(label, refined, mode)
        ctx.info(f"{name} {key}: discovered={key in discovered} acquired={key in acquired} "
                 f"resume={points.get(key)}")
        if label in SKIP_LABELS:
            ctx.check(f"D5 {name}: left out of discovery", key not in discovered)
        else:
            ctx.check(f"D5 {name}: discovered but not acquired", key in discovered and key not in acquired)
    key = attached["batch"]
    ctx.check("D5 attachment only (batch): acquired with resume point create",
              key in acquired and points.get(key) == "create", f"resume={points.get(key)}")

    # --- Single: one run per cell ----------------------------------------------------
    for (label, refined, mode), key in cells.items():
        if mode != "single":
            continue
        name = cell_name(label, refined, mode)
        run_id = "d5-" + name.replace(" ", "-").replace("+", "").replace("(", "").replace(")", "")
        rc, text, record, writes = prepare(ctx, run_id, "single", RFE_KEY=key)
        got = key in (record.get("acquired_keys") or [])
        point = (record.get("resume_points") or {}).get(key)
        ctx.info(f"{name} {key}: exit {rc}; acquired={got} resume={point}; writes {ctx.describe(writes)}; "
                 f"{text[-160:]}")
        if label == "strat-creator-rubric-pass" and not refined:
            ctx.expected_fail(f"D5 {name}: not acquired, nothing written", got,
                              f"acquired with resume {point}; writes {ctx.describe(writes)}", "P-11")
        else:
            ctx.check(f"D5 {name}: not acquired, nothing written", not got and not writes,
                      f"exit {rc}; resume {point}; writes {ctx.describe(writes)}")
    key = attached["single"]
    rc, text, record, writes = prepare(ctx, "d5-attachment-single", "single", RFE_KEY=key)
    point = (record.get("resume_points") or {}).get(key)
    ctx.check("D5 attachment only (single): acquired with resume point create",
              key in (record.get("acquired_keys") or []) and point == "create", f"exit {rc}; resume={point}")
