"""M8-rfe: M8's RFE chain only (rfe-creator, strat-creator, sign-off stand-in, epic-creator pr-40).

The rerun of M8 after its first run (markov-run-6251b466) completed the
Initiative chain (P-15, as pinned) but stopped the RFE chain at rfe-creator's
review on a seed without business justification. Same seed and checks as
m8.py, from its own reset; the Initiative and Outcome are still seeded but
not processed, so the epic-creator write checks keep them forbidden.
"""

from m8 import run as full


def run(ctx):
    full(ctx, chains=("rfe",))
