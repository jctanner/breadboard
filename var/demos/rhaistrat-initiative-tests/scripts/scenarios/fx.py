"""FX: the M4 fixture gate (plan Phase 3, "M4 fixture gate"; no model).

Run on the restored M4 end state (run-model-scenario start_from=<M4
snapshot>, snapshot_after=m4-fixture): it turns M4's output into the
producer fixture M6 and M7 start from, and checks it first. Only a passing
gate is snapshotted (the workflow's take_snapshot runs after the gate).

  1. Cohorts. M4's approved strategies: RHAISTRAT Features and Initiatives
     with strat-creator-rubric-pass. Both must be non-empty; an empty one
     (review said revise or reject) is an M4 result and stops the gate.
  2. Human sign-off: a NAMED STAND-IN FOR A PERSON. A seeded account,
     `signoff-reviewer`, adds strat-creator-human-sign-off to each approved
     ticket. epic-creator treats approved as both labels (P-13); nobody
     reads the strategy here, so this records a synthetic sign-off.
  3. Fields the consumers need (phase0/inventory-epic-creator.md):
     - project RHAI, where Epics go (not in the reset seed; created as the
       preflight does);
     - Target Version on the approved Features, which epic-creator's
       production Feature JQL filters on. The emulator has no such field, so
       it is customfield_10855 created as a string field holding
       `rhoai-3.6` (real Jira: a version picker), queried as cf[10855];
     - RHAI components (end-to-end's rhai_components list), which
       fetch_components.py caches and submission validates;
     - priority and summary, which the Epics copy.
  4. Strategies, where each type keeps it: an Initiative's in its own
     {key}-strategy.md (PR #100; the description is the Initiative's own),
     a Feature's in its description (the RFE path; it attaches only the
     review), which epic-creator main reads by default and PR #40's Feature
     workload through description_fallback. The sha256 (and an
     attachment's frontmatter `type`, which PR #40 checks) is printed.
  5. No approved ticket carries a lock label or epic-creator's processed
     label, and no Epic exists yet.

Writes: one Jira user, labels, the Target Version field and value, and the
RHAI components. Output: the usual report, plus a `fixture` info line (JSON).
"""

import base64
import hashlib
import json
from pathlib import Path

import yaml

from strat_runs import newest_strategy

TEST_DIR = Path(__file__).resolve().parent.parent.parent
E2E_VARS = TEST_DIR.parent / "end-to-end" / "vars.yaml"
SIGNOFF = "strat-creator-human-sign-off"
PASS = "strat-creator-rubric-pass"
REVIEWER = {"name": "signoff-reviewer", "password": "signoff-reviewer",
            "displayName": "Sign-off Reviewer (stand-in for a person)",
            "emailAddress": "signoff-reviewer@breadboard.local"}
TARGET_FIELD = "customfield_10855"
TARGET_VERSION = "rhoai-3.6"
LOCKS = ("strat-creator-processing", "epic-creator-auto-decomposed")


def as_reviewer():
    pair = f"{REVIEWER['name']}:{REVIEWER['password']}".encode()
    return {"Authorization": "Basic " + base64.b64encode(pair).decode()}


def frontmatter_type(text):
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    try:
        return (yaml.safe_load(text[3:end]) or {}).get("type") if end > 0 else None
    except yaml.YAMLError:
        return "<unparseable>"


def sign_off(ctx, case, keys):
    """The human sign-off STAND-IN: the seeded reviewer account labels each key (synthetic)."""
    r = ctx.jira.request("POST", "/rest/api/2/user", REVIEWER)
    ctx.check(f"{case} the stand-in reviewer account exists", r.status in (201, 400), f"HTTP {r.status} {r.text(200)}")
    for key in keys:
        r = ctx.jira.request("PUT", f"/rest/api/3/issue/{key}", {"update": {"labels": [{"add": SIGNOFF}]}},
                             headers=as_reviewer())
        ctx.check(f"{case} {key}: signed off by {REVIEWER['name']} (STAND-IN for a person, synthetic)",
                  r.status in (200, 204) and SIGNOFF in ctx.labels(key), f"HTTP {r.status}")


def set_target_version(ctx, case, features):
    """Target Version on the Features (customfield_10855, a string stand-in), checked by JQL."""
    from tools import jql_keys
    for key in features:
        r = ctx.jira.request("PUT", f"/rest/api/3/issue/{key}", {"fields": {TARGET_FIELD: TARGET_VERSION}})
        ctx.check(f"{case} {key}: Target Version {TARGET_VERSION} set ({TARGET_FIELD})", r.status in (200, 204),
                  f"HTTP {r.status} {r.text(200)}")
    by_version = sorted(jql_keys(ctx, f'project = RHAISTRAT AND cf[10855] = "{TARGET_VERSION}"'))
    ctx.check(f"{case} the Target Version JQL clause selects exactly those Features", by_version == sorted(features),
              f"selected {by_version}")


def seed_rhai(ctx, case):
    """Project RHAI (not in the emulator's reset seed; created as the preflight and
    end-to-end's seed-jira-project.yaml do) and its end-to-end components."""
    if ctx.jira.request("GET", "/rest/api/2/project/RHAI").status == 404:
        ctx.jira.request("POST", "/api/admin/import", {"issues": [{"key": "RHAI-1", "fields": {
            "project": {"key": "RHAI", "name": "Red Hat AI"}, "issuetype": {"name": "Epic"},
            "summary": "Bootstrap issue", "status": {"name": "Open"}}}]})
        ctx.jira.request("DELETE", "/rest/api/2/issue/RHAI-1")
    ctx.check(f"{case} project RHAI exists", ctx.jira.request("GET", "/rest/api/2/project/RHAI").status == 200)
    components = yaml.safe_load(E2E_VARS.read_text())["rhai_components"]
    for name in components:
        ctx.jira.request("POST", "/rest/api/2/component", {"name": name, "project": "RHAI"})  # 400: exists
    listed = {c["name"] for c in ctx.jira.request("GET", "/rest/api/3/project/RHAI/components").json or []}
    ctx.check(f"{case} RHAI has the {len(components)} end-to-end components", set(components) <= listed,
              f"missing {sorted(set(components) - listed)[:5]}")


def run(ctx):
    from tools import jql_keys

    features = sorted(jql_keys(ctx, f"project = RHAISTRAT AND issuetype = Feature AND labels = {PASS}"))
    initiatives = sorted(jql_keys(ctx, f"project = RHAISTRAT AND issuetype = Initiative AND labels = {PASS}"))
    ctx.info(f"FX cohorts on the restored M4 end state: Features {features}, Initiatives {initiatives}")
    ok = ctx.check("FX a non-empty cohort of approved (rubric-pass) Features", bool(features))
    ok = ctx.check("FX a non-empty cohort of approved (rubric-pass) Initiatives", bool(initiatives)) and ok
    if not ok:
        return
    cohort = features + initiatives

    # --- 2. the human sign-off stand-in -----------------------------------------
    sign_off(ctx, "FX", cohort)

    # --- 3. fields -------------------------------------------------------------
    set_target_version(ctx, "FX", features)
    seed_rhai(ctx, "FX")

    # --- 4. strategy attachments and the fields Epics copy ----------------------
    fixture = {"features": features, "initiatives": initiatives, "reviewer": REVIEWER["name"],
               "target_version": TARGET_VERSION, "strategies": {}}
    for key in cohort:
        f = ctx.jira.request("GET", f"/rest/api/3/issue/{key}?fields=summary,priority,labels,issuetype,"
                             "description").json["fields"]
        kind = f["issuetype"]["name"]
        attachment, text = newest_strategy(ctx, key)
        if kind == "Initiative":
            source, ok = f"{key}-strategy.md", bool(text)
            entry = {"source": "attachment", "attachment_id": (attachment or {}).get("id"),
                     "created": (attachment or {}).get("created"), "frontmatter_type": frontmatter_type(text)}
        else:
            text = json.dumps(f.get("description") or {}, sort_keys=True)
            source, ok = "description", "Strategy" in text or len(text) > 2000
            entry = {"source": "description", "attachment": bool(attachment)}
        ctx.check(f"FX {key} ({kind}): its strategy is in its {source}, with a summary and a priority",
                  ok and bool(f.get("summary")) and bool((f.get("priority") or {}).get("name")),
                  f"{len(text)} chars; priority {(f.get('priority') or {}).get('name')}")
        fixture["strategies"][key] = {"type": kind, "sha256": hashlib.sha256(text.encode()).hexdigest(),
                                      "chars": len(text), **entry}
        leftover = [x for x in f["labels"] if x in LOCKS or x.startswith("strat-creator-owner-")]
        ctx.check(f"FX {key}: no lock or epic-creator processed label", not leftover, f"{leftover}")

    # --- 5. nothing decomposed yet ------------------------------------------------
    epics = sorted(jql_keys(ctx, "project = RHAI AND issuetype = Epic"))
    ctx.check("FX no Epic exists yet", not epics, f"{epics}")
    ctx.info("fixture " + json.dumps(fixture, sort_keys=True))
