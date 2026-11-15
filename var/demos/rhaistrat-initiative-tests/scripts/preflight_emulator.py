#!/usr/bin/env python3
"""preflight_emulator.py: Phase 0.3 capability probes for the Jira emulator.

Where it sits: run by workflows/preflight-emulator.yaml on the Markov runner
(script_exec). It reads nothing from other runs and calls no model.

What it does:
  1. Refuses any JIRA_BASE that isn't a local emulator (jiralib.require_emulator).
  2. Resets the emulator and times the reset. THIS WIPES ALL EMULATOR DATA.
  3. Creates the projects and tickets it needs, then runs one probe per Jira
     capability that strat-creator PR #100, rfe-creator and epic-creator
     (main and PR #40) rely on. The capabilities come from the Phase 0.2
     inventories in ../phase0/.
  4. Prints one JSON report on stdout: {"probes": [...], "summary": {...}}.
     Each probe has an id, the tools that need it, ok (true/false), and the
     evidence (status codes, values seen).

A probe that fails is a capability gap to bridge, not a script error. The
script exits 0 whenever it produced a report, and exits 1 only if it crashed
before reporting.

Inputs (environment): JIRA_BASE, JIRA_USER, JIRA_TOKEN (see jiralib.py).
Usage: python3 preflight_emulator.py
"""
import json
import os
import sys
import time
import urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jiralib as J  # noqa: E402

PROBES = []  # (id, needed_by, function), in run order
CTX = {}     # keys and ids shared between probes


def probe(probe_id, needed_by):
    """Register a probe. The function returns (ok, evidence dict)."""
    def wrap(fn):
        PROBES.append((probe_id, needed_by, fn))
        return fn
    return wrap


def create_issue(project, issue_type, summary, extra=None):
    fields = {"project": {"key": project}, "issuetype": {"name": issue_type},
              "summary": summary, "description": J.adf(f"{summary}: seeded by preflight_emulator.py")}
    fields.update(extra or {})
    r = J.request("POST", "/rest/api/3/issue", {"fields": fields})
    if r.status not in (200, 201) or not (r.json or {}).get("key"):
        raise RuntimeError(f"create {project}/{issue_type}: HTTP {r.status} {r.text()}")
    return r.json["key"]


def labels_of(key):
    return J.request("GET", f"/rest/api/3/issue/{key}?fields=labels").json["fields"]["labels"]


def search(jql, max_results=50, token=None, method="POST"):
    if method == "POST":
        body = {"jql": jql, "maxResults": max_results, "fields": ["key"]}
        if token:
            body["nextPageToken"] = token
        return J.request("POST", "/rest/api/3/search/jql", body)
    query = {"jql": jql, "maxResults": max_results, "fields": "key"}
    if token:
        query["nextPageToken"] = token
    return J.request("GET", "/rest/api/3/search/jql?" + urllib.parse.urlencode(query))


def strip_adf(node):
    """ADF without the attrs Jira may add or drop (localId, empty attrs), for comparison."""
    if isinstance(node, dict):
        out = {}
        for k, v in node.items():
            if k == "attrs":
                v = {a: b for a, b in v.items() if a != "localId"}
                if not v:
                    continue
            out[k] = strip_adf(v)
        return out
    if isinstance(node, list):
        return [strip_adf(n) for n in node]
    return node


# ---------------------------------------------------------------------------
# Set-up: reset and the projects every probe needs
# ---------------------------------------------------------------------------

@probe("reset", ["all scenarios (one reset per scenario)"])
def p_reset():
    start = time.monotonic()
    r = J.request("POST", "/api/admin/reset", timeout=300)
    seconds = round(time.monotonic() - start, 2)
    return r.status == 200, {"status": r.status, "seconds": seconds}


@probe("projects", ["strat-creator (RHAISTRAT, RHAIRFE)", "rfe-creator (Initiatives in RHAISTRAT)",
                     "epic-creator (Epics in RHAI)"])
def p_projects():
    found = {}
    for key, name in (("RHAISTRAT", "Red Hat AI Strategy"), ("RHAIRFE", "Red Hat AI RFEs"),
                      ("RHAI", "Red Hat AI"), ("RHOAIENG", "Red Hat OpenShift AI Engineering")):
        r = J.request("GET", f"/rest/api/2/project/{key}")
        if r.status == 404:
            # Same bootstrap as var/demos/end-to-end/workflows/seed-jira-project.yaml.
            J.request("POST", "/api/admin/import", {"issues": [{"key": f"{key}-1", "fields": {
                "project": {"key": key, "name": name}, "issuetype": {"name": "Epic"},
                "summary": "Bootstrap issue", "status": {"name": "Open"}}}]})
            J.request("DELETE", f"/rest/api/2/issue/{key}-1")
            r = J.request("GET", f"/rest/api/2/project/{key}")
        found[key] = sorted(t["name"] for t in (r.json or {}).get("issueTypes", [])) if r.status == 200 else r.status
    # Initiatives live in RHAISTRAT (rfe-creator, since 2026-10-28). epic-creator
    # PR #40 still binds RHOAIENG; that is a code finding (P-12), not a need.
    need = {"RHAISTRAT": {"Feature", "Initiative"}, "RHAI": {"Epic"}}
    missing = {k: sorted(v - set(found.get(k) or [])) for k, v in need.items()
               if isinstance(found.get(k), int) or v - set(found.get(k) or [])}
    return not missing, {"issue_types": found, "missing": missing}


# ---------------------------------------------------------------------------
# Tickets and descriptions
# ---------------------------------------------------------------------------

@probe("create_tickets", ["strat-creator", "rfe-creator", "epic-creator"])
def p_create_tickets():
    CTX["initiative"] = create_issue("RHAISTRAT", "Initiative", "Preflight Initiative")
    CTX["feature"] = create_issue("RHAISTRAT", "Feature", "Preflight Feature")
    # strat-creator's CLAUDE.md names the RHAIRFE type "Feature Request"; fall back
    # so the link probes can still run, and report which type was used.
    rfe_type = "Feature Request"
    try:
        CTX["rfe"] = create_issue("RHAIRFE", rfe_type, "Preflight RFE")
    except RuntimeError:
        rfe_type = "Feature"
        CTX["rfe"] = create_issue("RHAIRFE", rfe_type, "Preflight RFE")
    evidence = {k: CTX[k] for k in ("initiative", "feature", "rfe")}
    evidence["rfe_issue_type"] = rfe_type
    return rfe_type == "Feature Request", evidence


@probe("adf_roundtrip", ["strat-creator (UncertainWrite on mismatch)", "rfe-creator"])
def p_adf_roundtrip():
    doc = {"type": "doc", "version": 1, "content": [
        {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "Strategy"}]},
        {"type": "paragraph", "content": [{"type": "text", "text": "bold", "marks": [{"type": "strong"}]}]},
        {"type": "bulletList", "content": [{"type": "listItem", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "item"}]}]}]},
        {"type": "table", "content": [{"type": "tableRow", "content": [{"type": "tableCell", "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "cell"}]}]}]}]}]}
    put = J.request("PUT", f"/rest/api/3/issue/{CTX['feature']}", {"fields": {"description": doc}})
    got = J.request("GET", f"/rest/api/3/issue/{CTX['feature']}?fields=description").json["fields"]["description"]
    same = strip_adf(got) == strip_adf(doc)
    return put.status in (200, 204) and same, {"put_status": put.status, "equal_ignoring_localId": same,
                                               "returned": got if not same else "(equal)"}


@probe("content_limit", ["strat-creator rfe-strategy (description overflow to attachment)"])
def p_content_limit():
    big = J.adf("x" * 40000)
    r = J.request("PUT", f"/rest/api/3/issue/{CTX['feature']}", {"fields": {"description": big}})
    ok = r.status == 400 and "CONTENT_LIMIT_EXCEEDED" in r.text(2000)
    return ok, {"status": r.status, "body": r.text(200)}


# ---------------------------------------------------------------------------
# Labels
# ---------------------------------------------------------------------------

@probe("labels_update_verbs", ["strat-creator (all label writes)", "rfe-creator", "epic-creator"])
def p_labels():
    key = CTX["initiative"]
    J.request("PUT", f"/rest/api/3/issue/{key}", {"update": {"labels": [{"add": "keep-me"}]}})
    J.request("PUT", f"/rest/api/3/issue/{key}", {"update": {"labels": [
        {"add": "strat-creator-processing"}, {"add": "strat-creator-owner-abc123"}]}})
    after_add = labels_of(key)
    J.request("PUT", f"/rest/api/3/issue/{key}", {"update": {"labels": [{"remove": "strat-creator-owner-abc123"}]}})
    after_remove = labels_of(key)
    ok = ({"keep-me", "strat-creator-processing", "strat-creator-owner-abc123"} <= set(after_add)
          and set(after_remove) == {"keep-me", "strat-creator-processing"})
    J.request("PUT", f"/rest/api/3/issue/{key}", {"update": {"labels": [
        {"remove": "keep-me"}, {"remove": "strat-creator-processing"}]}})
    return ok, {"after_add": after_add, "after_remove": after_remove}


# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------

INTAKE_JQL = ('project = RHAISTRAT AND issuetype = "Initiative" AND (labels = "initiative-autofix-rubric-pass") '
              'AND (labels NOT IN ("strat-creator-processing") OR labels IS EMPTY) '
              'AND status NOT IN ("Closed", "Resolved") ORDER BY key ASC')


@probe("intake_jql", ["strat-creator initiative intake (rendered from config/initiative-settings.yaml)"])
def p_intake_jql():
    J.request("PUT", f"/rest/api/3/issue/{CTX['initiative']}", {"update": {"labels": [
        {"add": "initiative-autofix-rubric-pass"}]}})
    J.request("PUT", f"/rest/api/3/issue/{CTX['feature']}", {"update": {"labels": [
        {"add": "initiative-autofix-rubric-pass"}]}})
    r = search(INTAKE_JQL)
    keys = [i["key"] for i in (r.json or {}).get("issues", [])]
    return r.status == 200 and keys == [CTX["initiative"]], {"status": r.status, "keys": keys,
                                                               "error": r.text() if r.status != 200 else None}


@probe("jql_clauses", ["strat-creator rfe-strategy intake", "epic-creator production JQL"])
def p_jql_clauses():
    results = {}
    for name, jql in {
        "cf_target_version": 'project = RHAIRFE AND cf[10855] in ("rhoai-3.6")',
        "status_release_pending": 'project = RHAIRFE AND status NOT IN ("Draft", "Release Pending")',
        "labels_is_empty": "project = RHAISTRAT AND labels IS EMPTY",
        "quoted_project": 'project = "RHAISTRAT"',
        "two_labels": 'labels = "strat-creator-rubric-pass" AND labels = "strat-creator-human-sign-off"',
    }.items():
        r = search(jql)
        results[name] = r.status if r.status == 200 else f"{r.status}: {r.text(150)}"
    return all(v == 200 for v in results.values()), results


@probe("search_paging_and_order", ["strat-creator batch slicing (nextPageToken, ORDER BY key)",
                                   "epic-creator (GET and POST /search/jql, isLast)"])
def p_paging():
    made = [create_issue("RHAISTRAT", "Initiative", f"Paging {i}") for i in range(10)]
    jql = 'project = RHAISTRAT AND issuetype = "Initiative" ORDER BY key ASC'
    evidence = {}
    for method in ("POST", "GET"):
        keys, token, pages, last_flags = [], None, 0, []
        while pages < 30:
            r = search(jql, max_results=4, token=token, method=method)
            if r.status != 200:
                evidence[method] = f"HTTP {r.status}: {r.text(150)}"
                break
            body = r.json or {}
            keys += [i["key"] for i in body.get("issues", [])]
            last_flags.append(body.get("isLast"))
            token, pages = body.get("nextPageToken"), pages + 1
            if not token:
                break
        evidence[method] = evidence.get(method) or {"pages": pages, "count": len(keys), "isLast": last_flags,
                                                     "numeric_order": keys == sorted(keys, key=lambda k: int(k.split("-")[1]))}
    expected = len(made) + 1  # plus the preflight Initiative
    ok = all(isinstance(v, dict) and v["count"] == expected and v["numeric_order"] and v["isLast"][-1] is True
             for v in evidence.values())
    return ok, evidence


# ---------------------------------------------------------------------------
# Attachments
# ---------------------------------------------------------------------------

@probe("attachments_same_name", ["strat-creator initiative strategy (append-only {key}-strategy.md, newest wins)",
                                 "epic-creator PR #40 (newest {key}-strategy.md)"])
def p_attachments():
    key = CTX["initiative"]
    name = f"{key}-strategy.md"
    first = J.upload_attachment(key, name, b"# version 1\n")
    second = J.upload_attachment(key, name, b"# version 2\n")
    atts = [a for a in J.request("GET", f"/rest/api/3/issue/{key}?fields=attachment").json["fields"]["attachment"]
            if a["filename"] == name]
    base = urllib.parse.urlsplit(J.base_url())
    origins_ok, downloads = True, []
    for a in atts:
        u = urllib.parse.urlsplit(a.get("content", ""))
        origins_ok &= (u.scheme, u.hostname, u.port) == (base.scheme, base.hostname, base.port)
        d = J.request("GET", a["content"]) if a.get("content", "").startswith("http") else None
        downloads.append({"id": a["id"], "created": a.get("created"), "status": d.status if d else None,
                          "redirect": d.headers.get("Location") if d else None, "bytes": d.body[:20].decode() if d else None})
    newest = max(atts, key=lambda a: (a.get("created", ""), int(a["id"]))) if atts else None
    newest_ok = bool(newest) and J.request("GET", newest["content"]).body == b"# version 2\n"
    CTX["attachment_ids"] = [a["id"] for a in atts]
    ok = (first.status in (200, 201) and second.status in (200, 201) and len(atts) == 2 and origins_ok
          and all(d["status"] == 200 for d in downloads) and newest_ok)
    return ok, {"upload_status": [first.status, second.status], "count": len(atts), "same_origin": origins_ok,
                "newest_is_second": newest_ok, "attachments": downloads,
                "created_distinct": len({d["created"] for d in downloads}) == len(downloads)}


# ---------------------------------------------------------------------------
# Links
# ---------------------------------------------------------------------------

@probe("link_types", ["strat-creator (Cloners)", "epic-creator (Blocks)", "rfe-creator (Work item split)"])
def p_link_types():
    r = J.request("GET", "/rest/api/2/issueLinkType")
    names = sorted(t["name"] for t in (r.json or {}).get("issueLinkTypes", []))
    missing = sorted({"Cloners", "Blocks", "Work item split", "Issue split"} - set(names))
    return not missing, {"names": names, "missing": missing}


@probe("cloners_direction", ["strat-creator rfe-strategy (clone readback)", "finding M1 (D9)"])
def p_cloners():
    r = J.request("POST", "/rest/api/3/issueLink", {"type": {"name": "Cloners"},
                  "inwardIssue": {"key": CTX["feature"]}, "outwardIssue": {"key": CTX["rfe"]}})
    links = J.request("GET", f"/rest/api/3/issue/{CTX['feature']}?fields=issuelinks").json["fields"]["issuelinks"]
    seen = [(l["type"]["name"], (l.get("outwardIssue") or {}).get("key"), (l.get("inwardIssue") or {}).get("key"))
            for l in links]
    ok = r.status in (200, 201) and ("Cloners", CTX["rfe"], None) in seen
    return ok, {"status": r.status, "links_on_clone": seen}


@probe("epic_cross_project_parent", ["epic-creator (Epic in RHAI with parent.key = strategy ticket)"])
def p_epic_parent():
    out = {}
    for label, parent in (("parent_feature", CTX["feature"]), ("parent_initiative", CTX["initiative"])):
        try:
            key = create_issue("RHAI", "Epic", f"Preflight Epic under {parent}", {"parent": {"key": parent}})
            got = J.request("GET", f"/rest/api/3/issue/{key}?fields=parent").json["fields"].get("parent") or {}
            out[label] = {"epic": key, "parent_seen": got.get("key")}
        except RuntimeError as exc:
            out[label] = str(exc)[:200]
    if all(isinstance(v, dict) for v in out.values()):
        a, b = out["parent_feature"]["epic"], out["parent_initiative"]["epic"]
        r = J.request("POST", "/rest/api/3/issueLink", {"type": {"name": "Blocks"},
                      "inwardIssue": {"key": b}, "outwardIssue": {"key": a}})
        out["blocks_link_status"] = r.status
    comp = J.request("GET", "/rest/api/3/project/RHAI/components")
    out["rhai_components"] = len(comp.json) if comp.status == 200 and isinstance(comp.json, list) else comp.status
    ok = (all(isinstance(out.get(k), dict) and out[k]["parent_seen"] for k in ("parent_feature", "parent_initiative"))
          and out.get("blocks_link_status") in (200, 201))
    return ok, out


# ---------------------------------------------------------------------------
# Comments, identity and history
# ---------------------------------------------------------------------------

@probe("comment_author_matches_myself", ["strat-creator initiative freshness (false StaleTicket otherwise)",
                                         "epic-creator (GET /myself accountId)"])
def p_comments():
    key = CTX["initiative"]
    body = J.adf("[Strat Creator] preflight review summary")
    post = J.request("POST", f"/rest/api/3/issue/{key}/comment", {"body": body})
    page = J.request("GET", f"/rest/api/3/issue/{key}/comment?startAt=0&maxResults=100").json or {}
    author = (page.get("comments") or [{}])[-1].get("author", {})
    me2 = J.request("GET", "/rest/api/2/myself")
    me3 = J.request("GET", "/rest/api/3/myself")
    ident = lambda d: {k: d.get(k) for k in ("accountId", "emailAddress", "name")}
    shared = {k for k, v in ident(author).items() if v and v == (me2.json or {}).get(k)}
    ok = post.status in (200, 201) and bool(shared) and me3.status == 200 and bool((me3.json or {}).get("accountId"))
    return ok, {"post_status": post.status, "author": ident(author), "myself_v2": ident(me2.json or {}),
                "myself_v3_status": me3.status, "myself_v3": ident(me3.json or {}), "shared_fields": sorted(shared),
                "comment_paging_keys": sorted(k for k in page if k != "comments")}


@probe("changelog", ["strat-creator batch deferral evidence (expand=changelog, /changelog paging)"])
def p_changelog():
    key = CTX["initiative"]
    r = J.request("GET", f"/rest/api/3/issue/{key}?fields=summary&expand=changelog")
    log = (r.json or {}).get("changelog") or {}
    paged = J.request("GET", f"/rest/api/3/issue/{key}/changelog?startAt=0&maxResults=100")
    ok = r.status == 200 and "histories" in log and "total" in log and log.get("total", 0) > 0 and paged.status == 200
    return ok, {"expand_status": r.status, "expand_keys": sorted(log), "total": log.get("total"),
                "changelog_route_status": paged.status}


# ---------------------------------------------------------------------------
# Workflow statuses, fields and reference data
# ---------------------------------------------------------------------------

@probe("statuses_and_transitions", ["strat-creator JQL (Closed, Resolved, Draft, Release Pending)",
                                    "rfe-creator --auto-approve (Approved transition)"])
def p_statuses():
    statuses = sorted(s["name"] for s in (J.request("GET", "/rest/api/2/status").json or []))
    trans = J.request("GET", f"/rest/api/3/issue/{CTX['initiative']}/transitions").json or {}
    names = sorted(t.get("name") for t in trans.get("transitions", []))
    missing = sorted({"Closed", "Resolved", "Draft", "Release Pending"} - set(statuses))
    return not missing and "Approved" in names + statuses, {"statuses": statuses, "missing_statuses": missing,
                                                            "initiative_transitions": names}


@probe("custom_fields_and_reference", ["strat-creator (customfield_10855 Target Version, project versions)",
                                       "rfe-creator and epic-creator (priorities)"])
def p_fields():
    fields = {f["id"]: f.get("name") for f in (J.request("GET", "/rest/api/2/field").json or [])}
    versions = (J.request("GET", "/rest/api/3/project/RHAISTRAT").json or {}).get("versions")
    priorities = sorted(p["name"] for p in (J.request("GET", "/rest/api/2/priority").json or []))
    missing_pri = sorted({"Blocker", "Critical", "Major", "Normal", "Minor", "Undefined"} - set(priorities))
    ok = "customfield_10855" in fields and versions is not None and not missing_pri
    return ok, {"customfield_10855": fields.get("customfield_10855"), "rhaistrat_versions": versions,
                "priorities": priorities, "missing_priorities": missing_pri}


@probe("request_body_audit", ["plan: request audit of forbidden description/summary PUTs (D3, D7-run)"])
def p_audit():
    # Write a labelled update, then read it back from the emulator's request
    # audit (GET /api/admin/requests): path as sent, status and body.
    before = J.request("GET", "/api/admin/requests?limit=1")
    if before.status != 200:
        return False, {"requests_status": before.status, "note": "no request audit API"}
    since = before.json["last_seq"]
    key = CTX["initiative"]
    marker = f"preflight-audit-{int(time.time())}"
    put = J.request("PUT", f"/rest/api/3/issue/{key}", {"update": {"labels": [{"add": marker}]}})
    entries = J.request("GET", f"/api/admin/requests?since={since}").json["requests"]
    hit = next((e for e in entries if e["method"] == "PUT" and e["path"] == f"/rest/api/3/issue/{key}"), None)
    ok = put.status == 204 and hit is not None and marker in hit["body"] and hit["status"] == 204
    return ok, {"put_status": put.status, "entries_since": len(entries),
                "recorded": {k: hit[k] for k in ("method", "path", "status", "user", "body_bytes")} if hit else None}


# ---------------------------------------------------------------------------
# Snapshots (P-10): last, because restoring rewinds the database
# ---------------------------------------------------------------------------

@probe("snapshot_keeps_attachments", ["plan: M6/M7 shared-input checkpoint (P-10, P-18)"])
def p_snapshot():
    # Snapshot, then change both the database (a new issue) and the attachment
    # files (delete one), restore, and check both rewound. Restore is
    # synchronous: the restored data is served when the call returns.
    key = CTX["initiative"]
    att_id = (CTX.get("attachment_ids") or [None])[0]
    snap = J.request("POST", "/api/admin/snapshots", {"label": "preflight"})
    name = (snap.json or {}).get("name")
    if snap.status not in (200, 201) or not name:
        return False, {"snapshot_status": snap.status, "body": snap.text()}
    later = create_issue("RHAISTRAT", "Feature", "created after the snapshot")
    deleted = J.request("DELETE", f"/rest/api/3/attachment/{att_id}").status if att_id else None
    started = time.monotonic()
    restore = J.request("POST", f"/api/admin/snapshots/{name}/restore")
    restore_s = round(time.monotonic() - started, 2)
    later_status = J.request("GET", f"/rest/api/3/issue/{later}").status
    atts = J.request("GET", f"/rest/api/3/issue/{key}?fields=attachment").json["fields"]["attachment"]
    target = next((a for a in atts if a["id"] == att_id), None)
    content = J.request("GET", target["content"]) if target else None
    ok = (restore.status == 200 and later_status == 404 and bool(target)
          and content is not None and content.status == 200 and content.body == b"# version 1\n")
    J.request("DELETE", f"/api/admin/snapshots/{name}")
    return ok, {"snapshot": name, "includes_attachments": snap.json.get("includes_attachments"),
                "attachment_deleted_status": deleted, "restore_status": restore.status, "restore_s": restore_s,
                "restore_body": restore.json, "issue_after_snapshot_status": later_status,
                "metadata_back": bool(target),
                "content_status": content.status if content else None,
                "content_bytes": content.body[:20].decode("utf-8", "replace") if content else None}


def main():
    J.require_emulator()
    results = []
    for probe_id, needed_by, fn in PROBES:
        try:
            ok, evidence = fn()
        except Exception as exc:  # a probe that crashes is a gap with its error as evidence
            ok, evidence = False, {"error": f"{type(exc).__name__}: {str(exc)[:300]}"}
        results.append({"id": probe_id, "ok": bool(ok), "needed_by": needed_by, "evidence": evidence})
        print(f"{'ok ' if ok else 'GAP'} {probe_id}", file=sys.stderr)
    gaps = [r["id"] for r in results if not r["ok"]]
    print(json.dumps({"jira_base": J.base_url(), "probes": results,
                      "summary": {"total": len(results), "ok": len(results) - len(gaps), "gaps": gaps}},
                     sort_keys=True))


if __name__ == "__main__":
    main()
