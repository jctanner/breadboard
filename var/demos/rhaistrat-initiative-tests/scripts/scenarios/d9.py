"""D9: the M1 pin (expected-fail): an RFE's clone lookup takes an Initiative.

An RHAIRFE with a Cloners link to an RHAISTRAT *Initiative*.
scripts/find_strat_for_rfe.py returns every Cloners-linked RHAISTRAT issue,
whatever its issue type, so the Initiative is taken as the RFE's STRAT
(finding M1, the Codex review's). The consequence is shown through
preparation: with the Initiative carrying strat-creator-rubric-pass, a
single rfe-strategy run (dry run, no writes) gives the RFE the Initiative's
gate as its own and skips it, although the RFE has no Feature.
"""

import json


def run(ctx):
    ctx.arch_context()
    rfe = ctx.create_issue("RHAIRFE", "Feature Request", "D9 RFE with no Feature")
    initiative = ctx.create_issue("RHAISTRAT", "Initiative", "D9 Initiative cloned from the RFE",
                                  labels=["initiative-autofix-rubric-pass", "strat-creator-rubric-pass"])
    r = ctx.jira.request("POST", "/rest/api/3/issueLink", {
        "type": {"name": "Cloners"}, "inwardIssue": {"key": rfe}, "outwardIssue": {"key": initiative}})
    if r.status != 201:
        raise RuntimeError(f"Cloners link: HTTP {r.status} {r.text()[:200]}")
    ctx.info(f"seeded RFE {rfe}, Initiative {initiative}, Cloners link")

    rc, out, err = ctx.script("scripts/find_strat_for_rfe.py", rfe, "--json")
    found = [entry.get("key") for entry in (json.loads(out) if rc == 0 and out.strip() else [])]
    ctx.expected_fail("D9 find_strat_for_rfe.py ignores the Cloners-linked Initiative", initiative in found,
                      f"exit {rc}; returned {found}", "M1")

    rc, text, record, _, _ = ctx.prepare("d9-single", "single", STRAT_DRY_RUN="1", RFE_KEY=rfe)
    skipped = [item.get("rfe") if isinstance(item, dict) else item for item in record.get("skipped") or []]
    ctx.info(f"rfe-strategy single (dry run): exit {rc}; acquired {record.get('acquired_keys')}; "
             f"skipped {record.get('skipped')}; resume {record.get('resume_points')}; {text[-200:]}")
    ctx.expected_fail("D9 the RFE is prepared for create, not skipped on the Initiative's gate",
                      rc == 78 or rfe in skipped, f"exit {rc}; skipped {skipped}", "M1")
