"""D2: the Initiative intake gate (batch discovery, no writes).

STRAT_TYPE=initiative-strategy discovery must return exactly the open
Initiatives labelled initiative-autofix-rubric-pass and not
strat-creator-processing (config/initiative-settings.yaml). It must leave out
unlabelled Initiatives, a Closed one, and RHAISTRAT Features carrying the
same label: the query's issue-type clause is the only thing keeping those
out. Pinned (P-14): an Initiative also labelled rfe-creator's
initiative-needs-attention is selected, and so is one without
initiative-autofix-opt-in; the plan expects both to be found here.

Discovery is checked twice: `scripts/list-rfe-ids.py --jql-default --type
initiative-strategy` directly, and `prepare_run.py batch` as a dry run (what
a batch run does; no locks, no Jira writes). Both must agree.
"""

PASS_LABEL = "initiative-autofix-rubric-pass"


def close(ctx, key):
    r = ctx.jira.request("GET", f"/rest/api/3/issue/{key}/transitions")
    tid = next((t["id"] for t in (r.json or {}).get("transitions", []) if t["name"].lower() == "close"), None)
    if tid is None:
        raise RuntimeError(f"{key}: no Close transition ({r.text()[:200]})")
    r = ctx.jira.request("POST", f"/rest/api/3/issue/{key}/transitions", {"transition": {"id": tid}})
    if r.status not in (200, 204):
        raise RuntimeError(f"{key}: close HTTP {r.status}")


def run(ctx):
    version = ctx.arch_context()
    seed = {
        # name: (issue type, labels, want selected)
        "passing": ("Initiative", [PASS_LABEL, "initiative-autofix-opt-in"], True),
        "unlabelled": ("Initiative", [], False),
        "locked": ("Initiative", [PASS_LABEL, "strat-creator-processing"], False),
        "closed": ("Initiative", [PASS_LABEL], False),
        "feature with the label": ("Feature", [PASS_LABEL], False),
        "needs-attention (P-14)": ("Initiative", [PASS_LABEL, "initiative-needs-attention"], None),
        "not opted in (P-14)": ("Initiative", [PASS_LABEL], None),
    }
    keys = {}
    for name, (issue_type, labels, _) in seed.items():
        keys[name] = ctx.create_issue("RHAISTRAT", issue_type, f"D2 {name}", labels=labels)
    close(ctx, keys["closed"])
    ctx.info("seeded " + ", ".join(f"{name}={key}" for name, key in keys.items()))

    rc, out, err = ctx.script("scripts/list-rfe-ids.py", "--jql-default", "--type", "initiative-strategy",
                              "--verbose")
    listed = set(out.split())
    ctx.check("D2 list-rfe-ids.py --jql-default --type initiative-strategy runs", rc == 0, err.strip()[-200:])
    for line in err.strip().splitlines()[-12:]:
        ctx.info(f"list-rfe-ids: {line[:200]}")

    rc, text, record, writes, _ = ctx.prepare("d2-batch", "batch", STRAT_DRY_RUN="1", STRAT_TYPE="initiative-strategy")
    prepared = set(record.get("input_keys") or [])
    ctx.check("D2 prepare_run.py batch (dry run) runs", rc in (0, 78), f"exit {rc}; {text[-200:]}")
    ctx.check("D2 prepare_run.py batch discovers what list-rfe-ids.py lists", prepared == listed,
              f"prepare {sorted(prepared)}; list {sorted(listed)}")
    ctx.check("D2 dry-run discovery makes no Jira writes", not writes, ctx.describe(writes))
    ctx.info(f"architecture {version}; discovered {sorted(listed)}")

    for name, (_, _, want) in seed.items():
        selected = keys[name] in listed
        if want is None:
            ctx.expected_fail(f"D2 excludes the {name} Initiative", selected,
                              f"{keys[name]} selected={selected}", "P-14")
        else:
            ctx.check(f"D2 {'selects' if want else 'excludes'} the {name} ticket", selected == want,
                      f"{keys[name]} selected={selected}")
