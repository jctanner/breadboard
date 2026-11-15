"""D11: the recorded hand-off contract to epic-creator (no Jira).

Runs the PR's own tests/test_epic_handoff.py and prints the pinned gap set,
which must be exactly {issue_type, target_version}. This is the recorded
contract only; Phase 3 tests the real consumer.
"""

import sys

EXPECTED = {"issue_type", "target_version"}


def run(ctx):
    rc, out, err = ctx.script("-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_epic_handoff.py")
    ctx.check("D11 tests/test_epic_handoff.py passes", rc == 0, (out or err).strip().splitlines()[-1][:160])
    sys.path.insert(0, str(ctx.clone / "tests"))
    sys.path.insert(0, str(ctx.clone / "scripts"))
    import test_epic_handoff  # the PR's own gap function and registry
    gaps = test_epic_handoff.handoff_gaps(test_epic_handoff.type_registry.load().get("initiative-strategy"))
    ctx.check("D11 initiative-strategy hand-off gaps are exactly {issue_type, target_version}",
              set(gaps) == EXPECTED, f"gaps {sorted(gaps)}")
