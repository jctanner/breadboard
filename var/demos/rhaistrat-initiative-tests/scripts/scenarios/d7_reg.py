"""D7-reg: mixed ids at strat-creator's type registry (no Jira).

`scripts/type_registry.py resolve --headless --json` is the only place a run's
ids meet the type rules. Pinned: an Initiative key next to an RFE key
resolves to rfe-strategy with no error (P-9, latent: no production path
passes such a list). The other cases must be refused as documented.
"""

CASES = [
    # (name, args, expected exit, expected type or error text)
    ("Initiative key with an RFE key", ["RHAISTRAT-5", "RHAIRFE-7"], 0, "rfe-strategy"),
    ("a RHAISTRAT key alone is ambiguous", ["RHAISTRAT-5"], 3, "ambiguous type"),
    ("conflicting local ids", ["ISTRAT-1", "RHAIRFE-7"], 1, "conflicting type signals"),
    ("--type initiative-strategy with an RFE id", ["--type", "initiative-strategy", "RHAIRFE-7"], 1,
     "conflicting type signals"),
    ("--type initiative-strategy with a RHAISTRAT key", ["--type", "initiative-strategy", "RHAISTRAT-5"], 0,
     "initiative-strategy"),
    ("an RFE id alone", ["RHAIRFE-7"], 0, "rfe-strategy"),
]


def run(ctx):
    for name, args, want_rc, want in CASES:
        rc, out, err = ctx.script("scripts/type_registry.py", "resolve", "--headless", "--json", *args)
        text = (out + err).strip().replace("\n", " ")
        if want_rc == 0:
            import json
            got = (json.loads(out) if rc == 0 else {}).get("type")
            outcome = rc == 0 and got == want
        else:
            got, outcome = None, rc == want_rc and want in text
        detail = f"exit {rc}; {got or text[:160]}"
        if name == "Initiative key with an RFE key":
            # The defect is the silent resolution; it is pinned while it happens.
            ctx.expected_fail(f"D7-reg {name}: refused as mixed", outcome, detail, "P-9")
        else:
            ctx.check(f"D7-reg {name}", outcome, detail)
