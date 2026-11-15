"""Shared pieces of the epic-creator scenarios (M6 main, M7 PR #40).

Where it sits: imported by m6.py and m7.py. Both start from the FX
snapshot (the M4 end state with the stand-in sign-off, Target Version and
RHAI components). One Workload is one fresh clone (its own working
directory, P-21), set up as epic-creator's Fullsend pre-script does:
architecture context provided (the pinned snapshot, EPIC_SKIP_BOOTSTRAP=1
for the agent) and the RHAI components fetched for real.

  - Workload(ctx, branch, label, workload=None): clone, venv, context,
    components;
  - .intake(jql, ids_name, skip_flag): fetch_strategy.py fetch, the
    discovery entrypoint (no model, no Jira writes); returns (rc, ids, err);
  - .decompose(case, jql, skip_flag): the agent, /epic-decompose --jql ...
    --headless (and --workload on PR #40);
  - .passing(ids): the sources whose decomp review passed;
  - .submit(ids): scripts/submit.py [--workload W] <ids>;
  - check_epics(ctx, case, sources, writes, forbidden): the Epics in RHAI
    and the writes, after a submit.

The JQL is the production query: epic-creator has none of its own
(phase0/inventory-epic-creator.md 1.2). Features: both strat-creator labels
and Target Version (cf[10855], seeded by FX). Initiatives: PR #40's
documented query, bound to RHAISTRAT on the patched branch (P-12).
"""

import json

import yaml

from strat_runs import newest_strategy, write_keys
from tools import agent, clone, jql_keys, read_ids, tool, venv

FEATURE_JQL = ('project = RHAISTRAT AND issuetype = Feature AND labels = strat-creator-rubric-pass '
               'AND labels = strat-creator-human-sign-off AND cf[10855] = "rhoai-3.6"')
INITIATIVE_JQL = ('project = RHAISTRAT AND issuetype = Initiative AND labels = strat-creator-rubric-pass '
                  'AND labels = strat-creator-human-sign-off AND labels != epic-creator-auto-decomposed')
# M6a's untyped probe: no issue-type clause, as a caller could write it.
UNTYPED_JQL = 'project = RHAISTRAT AND labels = strat-creator-rubric-pass AND labels = strat-creator-human-sign-off'
PROCESSED = "epic-creator-auto-decomposed"
NEEDS_COMPONENT = "epic-creator-needs-component"
AGENT_ENV = {"EPIC_SKIP_BOOTSTRAP": "1"}


def frontmatter(path):
    text = path.read_text() if path.exists() else ""
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    try:
        return yaml.safe_load(text[3:end]) or {} if end > 0 else {}
    except yaml.YAMLError:
        return {}


class Workload:
    def __init__(self, ctx, branch, label, workload=None):
        self.ctx, self.branch, self.label, self.workload = ctx, branch, label, workload
        self.path, self.sha = clone(ctx, "epic-creator", branch, label=f"epic-creator-{label}")
        self.bin = venv(ctx, self.path)
        ctx.arch_context(target=self.path)
        rc, out, err = self.run("python3", "scripts/fetch_components.py", *self.flag())
        cache = self.path / ".context/rhai-components.txt"
        count = len([x for x in cache.read_text().splitlines() if x.strip()]) if cache.exists() else 0
        ctx.check(f"{label}: fetch_components.py caches the RHAI components", rc == 0 and count > 0,
                  f"rc {rc}; {count} components; {(err or out).strip()[-200:]}")

    def flag(self):
        return ["--workload", self.workload] if self.workload else []

    def run(self, *args, env=None, timeout=900):
        return tool(self.ctx, self.path, self.bin, *args, env=env, timeout=timeout)

    def intake(self, jql, ids_name, skip_flag):
        rc, out, err = self.run("python3", "scripts/fetch_strategy.py", "fetch", jql, "--ids-file",
                                f"tmp/{ids_name}", skip_flag, *self.flag())
        for line in err.strip().splitlines()[-8:]:
            self.ctx.info(f"{self.label} intake: {line[:220]}")
        return rc, read_ids(self.path / "tmp" / ids_name), err

    def check_bodies(self, keys):
        """Each strat-task holds the ticket's strategy: an Initiative's attachment verbatim; a
        Feature's description (ADF, converted to markdown), checked by its heading texts."""
        for key in keys:
            task = self.path / "artifacts/strat-tasks" / f"{key}.md"
            body = task.read_text() if task.exists() else ""
            f = self.ctx.jira.request("GET", f"/rest/api/3/issue/{key}?fields=issuetype,description").json["fields"]
            if f["issuetype"]["name"] == "Initiative":
                _, text = newest_strategy(self.ctx, key)
                ok, what = bool(text) and text.strip() in body, f"attachment {len(text)} chars"
            else:
                headings = [node_text(n) for n in (f.get("description") or {}).get("content", [])
                            if n.get("type") == "heading"]
                missing = [h for h in headings if h not in body]
                ok, what = bool(headings) and not missing, f"{len(headings)} headings; missing {missing[:3]}"
            self.ctx.check(f"{self.label} {key}: the strat-task holds its strategy", ok,
                           f"task {task.exists()}; {len(body)} chars; {what}")

    def decompose(self, case, jql, skip_flag):
        flags = " ".join(self.flag())
        prompt = f"/epic-decompose --jql '{jql}' {skip_flag} {flags} --headless".replace("  ", " ")
        return agent(self.ctx, case, self.path, self.bin, prompt, env=AGENT_ENV)

    def reviews(self, ids):
        out = {}
        for key in ids:
            fm = frontmatter(self.path / "artifacts/epic-reviews" / f"{key}-decomp-review.md")
            out[key] = {k: fm.get(k) for k in ("pass", "score", "recommendation")}
        self.ctx.info(f"{self.label} decomp reviews: {json.dumps(out)}")
        return out

    def passing(self, ids):
        return sorted(k for k, v in self.reviews(ids).items() if v.get("pass") is True)

    def submit(self, ids):
        rc, out, err = self.run("python3", "scripts/submit.py", *self.flag(), *ids, timeout=1800)
        for line in (out + err).strip().splitlines()[-20:]:
            self.ctx.info(f"{self.label} submit: {line[:220]}")
        return rc


def node_text(node):
    """The plain text of an ADF node."""
    if node.get("type") == "text":
        return node.get("text", "")
    return "".join(node_text(c) for c in node.get("content") or [])


def epics_of(ctx, key):
    return jql_keys(ctx, f"project = RHAI AND issuetype = Epic AND parent = {key}",
                    fields="labels,components,parent,issuelinks")


def check_epics(ctx, case, sources, writes, forbidden):
    """After a submit: Epics parented on each source, Blocks links among them, the processed
    label, and writes only on the sources and their new Epics (never on `forbidden`)."""
    own = set(sources)
    for key in sources:
        epics = epics_of(ctx, key)
        ctx.check(f"{case} {key}: Epics in RHAI with parent {key}", bool(epics), f"{sorted(epics)}")
        own |= set(epics)
        created = all("epic-creator-auto-created" in f.get("labels", []) for f in epics.values())
        ctx.check(f"{case} {key}: every Epic carries epic-creator-auto-created", created)
        blocks = sorted({(link.get("outwardIssue") or link.get("inwardIssue") or {}).get("key")
                         for f in epics.values() for link in f.get("issuelinks") or []
                         if link.get("type", {}).get("name") == "Blocks"} - {None})
        ctx.check(f"{case} {key}: Blocks links stay among its own Epics", set(blocks) <= set(epics),
                  f"linked {blocks}")
        no_component = sorted(k for k, f in epics.items() if NEEDS_COMPONENT in f.get("labels", []))
        ctx.info(f"{case} {key}: {len(epics)} Epics; Blocks-linked {len(blocks)}; "
                 f"components {sorted({c['name'] for f in epics.values() for c in f.get('components') or []})}; "
                 f"{NEEDS_COMPONENT}: {no_component}")
        ctx.check(f"{case} {key}: marked {PROCESSED}", PROCESSED in ctx.labels(key))
    touched = write_keys(writes)
    foreign = sorted(set(touched) - own - {"<create>"})
    ctx.check(f"{case} every write names a decomposed source or one of its Epics", not foreign,
              f"foreign {foreign}: {[touched[k][:2] for k in foreign]}")
    hit = sorted(set(touched) & set(forbidden))
    ctx.check(f"{case} nothing is written to {sorted(forbidden)}", not hit, f"{hit}")
    ctx.info(f"{case} writes: {len(writes)}; per key {json.dumps({k: len(v) for k, v in sorted(touched.items())})}")
