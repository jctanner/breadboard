"""D7-run: mixed input to a real run's preparation (prepare_run.py).

Live mode (STRAT_DRY_RUN=0), so a lock would be a Jira write. Each refused
input must exit 1 with its documented message and the emulator's request
audit must show zero writes for it. Then the case the inventory flags: a
RHAISTRAT *Feature* key with STRAT_TYPE=initiative-strategy matches the
input pattern (RHAISTRAT-NNNN). Pinned (P-30, first seen in
markov-run-a05cbde9): preparation never checks the ticket's issue type, so
the Feature is accepted, locked (a Jira write) and given resume point
create. Any lock is released afterwards.
"""

def prepare(ctx, n, mode, release=True, **env):
    rc, text, record, writes, state = ctx.prepare(f"d7run-{n}", mode, release=release, **env)
    return rc, text, writes, state, record


def run(ctx):
    version = ctx.arch_context()
    ctx.info(f"architecture context {version}")
    initiative = ctx.create_issue("RHAISTRAT", "Initiative", "D7-run Initiative",
                                  labels=["initiative-autofix-rubric-pass"])
    rfe = ctx.create_issue("RHAIRFE", "Feature Request", "D7-run RFE")
    feature = ctx.create_issue("RHAISTRAT", "Feature", "D7-run Feature",
                               labels=["initiative-autofix-rubric-pass"])
    ctx.info(f"seeded Initiative {initiative}, RFE {rfe}, Feature {feature}")

    refused = [
        ("an Initiative key with STRAT_TYPE empty", "single", {"RFE_KEY": initiative},
         "must be a rfe-strategy input key"),
        ("an RFE key with STRAT_TYPE=initiative-strategy", "single",
         {"RFE_KEY": rfe, "STRAT_TYPE": "initiative-strategy"}, "must be a initiative-strategy input key"),
        ("initiative-strategy with CONFIG_FILE (single)", "single",
         {"RFE_KEY": initiative, "STRAT_TYPE": "initiative-strategy", "CONFIG_FILE": "config/subset.yaml"},
         "runs in single or default-JQL batch mode only"),
        ("initiative-strategy with CONFIG_FILE (batch)", "batch",
         {"STRAT_TYPE": "initiative-strategy", "CONFIG_FILE": "config/subset.yaml"},
         "runs in single or default-JQL batch mode only"),
        ("initiative-strategy in resume mode", "resume",
         {"STRAT_TYPE": "initiative-strategy", "STRAT_RESUME_KEY": initiative},
         "runs in single or default-JQL batch mode only"),
        ("an unknown STRAT_TYPE", "single", {"RFE_KEY": rfe, "STRAT_TYPE": "no-such-type"},
         "STRAT_TYPE must be one of"),
    ]
    for n, (name, mode, env, message) in enumerate(refused, 1):
        rc, text, writes, _, _ = prepare(ctx, n, mode, **env)
        ctx.check(f"D7-run refuses {name}", rc == 1 and message in text, f"exit {rc}; {text[:200]}")
        ctx.check(f"D7-run {name}: no Jira writes", not writes, ctx.describe(writes))

    # The RHAISTRAT Feature key as an Initiative: record what happens.
    n = len(refused) + 1
    rc, text, writes, state, record = prepare(ctx, n, "single", release=False, RFE_KEY=feature,
                                              STRAT_TYPE="initiative-strategy")
    ctx.info(f"Feature-as-Initiative: exit {rc}; {text[:240]}")
    ctx.info(f"Feature-as-Initiative: acquired {record.get('acquired_keys')}, skipped {record.get('skipped')}, "
             f"resume_points {record.get('resume_points')}")
    ctx.info(f"Feature-as-Initiative: Jira writes {ctx.describe(writes)}")
    ctx.info(f"Feature-as-Initiative: labels now {ctx.labels(feature)}")
    if (state / "owned-rfe-ids.txt").exists():
        rc_rel, out_rel, err_rel = ctx.script(".fullsend/shared/release-locks.sh", str(state))
        ctx.info(f"Feature-as-Initiative: release-locks exit {rc_rel}; {(out_rel + err_rel).strip()[:200]}")
    ctx.expected_fail("D7-run refuses a RHAISTRAT Feature key as an initiative-strategy input",
                      rc == 0 and feature in (record.get("acquired_keys") or []),
                      f"exit {rc}; acquired {record.get('acquired_keys')}; writes {ctx.describe(writes)}", "P-30")
    leftover = [label for label in ctx.labels(feature) if label.startswith("strat-creator-")]
    ctx.check("D7-run Feature-as-Initiative leaves no strat-creator lock labels after release",
              not leftover, f"labels {leftover}")
