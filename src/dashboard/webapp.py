"""Flask web application for the bug bash reporting dashboard."""

import json
import os
import queue
import shutil
import stat
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import requests
import urllib3
from flask import Flask, render_template, jsonify, abort, redirect, Response, request, url_for
from jinja2 import FileSystemLoader
from urllib3.exceptions import InsecureRequestWarning

from src.dashboard.report_data import (
    load_all_issues, load_single_issue,
    load_pipeline_status,
)
from src.cli.paths import discover_models, model_workspace
from src.dashboard.rfe_data import load_rfe_issues, load_single_rfe, load_strat_issues, load_single_strat, load_epic_issues
from src.dashboard.ticket_data import TicketAggregator, not_deployed

# K8s orchestration (imported lazily to avoid requiring K8s client when not needed)
try:
    from src.dashboard.k8s_orchestrator import PipelineOrchestrator
    _orchestrator = None
    def get_orchestrator():
        global _orchestrator
        if _orchestrator is None:
            _orchestrator = PipelineOrchestrator()
        return _orchestrator
    K8S_AVAILABLE = True
except ImportError:
    K8S_AVAILABLE = False
    def get_orchestrator():
        return None

try:
    from src.dashboard.openshell_orchestrator import (
        OPEN_SHELL_AVAILABLE,
        OpenShellOrchestrator,
    )
    _openshell_orchestrator = None

    def get_openshell_orchestrator():
        global _openshell_orchestrator
        if _openshell_orchestrator is None:
            _openshell_orchestrator = OpenShellOrchestrator()
        return _openshell_orchestrator
except ImportError:
    OPEN_SHELL_AVAILABLE = False

    def get_openshell_orchestrator():
        return None

EXECUTION_AVAILABLE = K8S_AVAILABLE or OPEN_SHELL_AVAILABLE

# ---------------------------------------------------------------------------
# In-memory pipeline state (single-process Flask dev server)
# ---------------------------------------------------------------------------

_pipeline_state = {
    "running": False,
    "manifest": None,       # full manifest from controller
    "jobs": {},             # (issue_key, model) -> {status, phase, started_at, ...}
    "events": [],           # recent events for SSE replay (capped)
    "sse_subscribers": [],  # list of queue.Queue for SSE push
}
_state_lock = threading.Lock()
_MAX_EVENTS = 5000


def _check_openshell(service: dict[str, str]) -> dict[str, str]:
    """The OpenShell gateway speaks gRPC; ask its Health RPC through the SDK."""
    if not OPEN_SHELL_AVAILABLE:
        return {**service, "status": "down", "detail": "OpenShell SDK not available in the dashboard"}
    from openshell import SandboxClient
    from openshell._proto import openshell_pb2

    try:
        with SandboxClient(service["url"], tls=None, timeout=3.0) as client:
            health = client.health()
    except Exception as exc:  # grpc.RpcError and connection failures
        return {**service, "status": "down", "detail": str(exc).splitlines()[0][:200]}
    state = openshell_pb2.ServiceStatus.Name(health.status).removeprefix("SERVICE_STATUS_").lower()
    detail = f"{state}, version {health.version}" if health.version else state
    return {**service, "status": "up" if health.status == openshell_pb2.SERVICE_STATUS_HEALTHY else "down",
            "detail": detail}


def _check_service(service: dict[str, str]) -> dict[str, str]:
    """Return a small live status record without exposing credentials."""
    if service.get("check") == "openshell":
        return _check_openshell(service)
    verify_tls = os.getenv("NO_SSL_VERIFY", "0") != "1"
    try:
        response = requests.get(
            service["check_url"],
            timeout=3,
            verify=verify_tls,
        )
        response.raise_for_status()
        return {**service, "status": "up", "detail": f"HTTP {response.status_code}"}
    except requests.RequestException as exc:
        if not_deployed(exc):
            return {**service, "status": "not deployed", "detail": "Host name does not resolve"}
        return {**service, "status": "down", "detail": str(exc)}


def _system_status() -> dict[str, object]:
    """Collect live service status and the dashboard's deployment metadata."""
    if os.getenv("NO_SSL_VERIFY", "0") == "1":
        urllib3.disable_warnings(InsecureRequestWarning)

    jira = os.getenv(
        "BREADBOARD_JIRA_URL",
        "https://jira-emulator.ai-pipeline.svc.cluster.local",
    ).rstrip("/")
    github = os.getenv(
        "GITHUB_API_URL",
        "https://github-emulator.ai-pipeline.svc.cluster.local/api/v3",
    ).rstrip("/")
    gitlab = os.getenv(
        "GITLAB_API_URL",
        "https://gitlab-emulator.ai-pipeline.svc.cluster.local/api/v4",
    ).rstrip("/")
    services = [
        # The emulator does not implement Jira's serverInfo endpoint. Its
        # priority metadata endpoint is used by its own container readiness
        # probe and is a stable read-only connectivity check.
        {"name": "Jira emulator", "url": jira, "check_url": f"{jira}/rest/api/2/priority"},
        {"name": "GitHub emulator", "url": github, "check_url": f"{github}/"},
        {"name": "GitLab emulator", "url": gitlab, "check_url": f"{gitlab}/version"},
        {
            "name": "MLflow",
            "url": os.getenv("MLFLOW_TRACKING_URI", "http://mlflow.ai-pipeline.svc.cluster.local:5000").rstrip("/"),
            "check_url": f"{os.getenv('MLFLOW_TRACKING_URI', 'http://mlflow.ai-pipeline.svc.cluster.local:5000').rstrip('/')}/health",
        },
        {
            "name": "Markovd",
            "url": os.getenv("MARKOVD_URL", "http://markovd.ai-pipeline.svc.cluster.local:8080").rstrip("/"),
            "check_url": f"{os.getenv('MARKOVD_URL', 'http://markovd.ai-pipeline.svc.cluster.local:8080').rstrip('/')}/api/v1/health",
        },
        {
            "name": "Observatory",
            "url": os.getenv("OBSERVATORY_URL", "http://observatory.ai-pipeline.svc.cluster.local:8000").rstrip("/"),
            "check_url": f"{os.getenv('OBSERVATORY_URL', 'http://observatory.ai-pipeline.svc.cluster.local:8000').rstrip('/')}/healthz",
        },
        {
            # All model traffic goes through the relay; /health is its own probe.
            "name": "Model Relay",
            "url": os.getenv("PIPELINE_MODEL_RELAY_URL", "http://model-relay.ai-pipeline.svc.cluster.local:8080")
            .rstrip("/").removesuffix("/v1"),
            "check_url": os.getenv("PIPELINE_MODEL_RELAY_URL", "http://model-relay.ai-pipeline.svc.cluster.local:8080")
            .rstrip("/").removesuffix("/v1") + "/health",
        },
        {
            "name": "OpenShell gateway",
            "url": os.getenv("OPENSHELL_GATEWAY_ENDPOINT", "openshell.openshell-system.svc.cluster.local:8080"),
            "check": "openshell",
        },
        {
            "name": "Fullsend Mint",
            "url": os.getenv("FULLSEND_MINT_URL", "https://fullsend-mint-dev.ai-pipeline.svc.cluster.local:8080").rstrip("/"),
            "check_url": f"{os.getenv('FULLSEND_MINT_URL', 'https://fullsend-mint-dev.ai-pipeline.svc.cluster.local:8080').rstrip('/')}/health",
        },
    ]
    with ThreadPoolExecutor(max_workers=len(services)) as executor:
        services = list(executor.map(_check_service, services))
    for service in services:
        service.pop("check_url", None)
        service.pop("check", None)

    return {
        "services": services,
        "cluster": {
            "namespace": os.getenv("KUBERNETES_NAMESPACE", "ai-pipeline"),
            "platform": "K3s",
            "storage_class": "local-path",
        },
        "ticket_browser": {
            "sources": "Jira, GitHub, GitLab",
            "work_items": "Issues, pull requests, merge requests",
            "closed_by_default": True,
            "pagination": "Fetches all emulator pages before filtering",
        },
    }


def _broadcast_sse(data: dict) -> None:
    """Push a JSON event to all SSE subscriber queues."""
    msg = json.dumps(data)
    with _state_lock:
        dead = []
        for i, q in enumerate(_pipeline_state["sse_subscribers"]):
            try:
                q.put_nowait(msg)
            except queue.Full:
                dead.append(i)
        # Remove dead/full queues in reverse order
        for i in reversed(dead):
            _pipeline_state["sse_subscribers"].pop(i)


def _handle_manifest(payload: dict) -> None:
    """Process a manifest message — resets all prior state."""
    with _state_lock:
        _pipeline_state["running"] = True
        _pipeline_state["manifest"] = payload
        _pipeline_state["events"] = []
        _pipeline_state["jobs"] = {}
        for job in payload.get("jobs", []):
            jk = (job["key"], job["model"])
            _pipeline_state["jobs"][jk] = {
                "key": job["key"],
                "model": job["model"],
                "status": "pending",
                "phase": None,
                "started_at": None,
                "completed_at": None,
                "error": None,
            }
    _broadcast_sse(payload)


def _handle_event(payload: dict) -> None:
    """Process an individual event — updates job state in place."""
    issue_key = payload.get("issue_key", "")
    model = payload.get("model", "")
    event = payload.get("event", "")
    phase = payload.get("phase", "")
    timestamp = payload.get("timestamp", "")

    with _state_lock:
        # Append to recent events (capped)
        _pipeline_state["events"].append(payload)
        if len(_pipeline_state["events"]) > _MAX_EVENTS:
            _pipeline_state["events"] = _pipeline_state["events"][-_MAX_EVENTS:]

        jk = (issue_key, model)
        job = _pipeline_state["jobs"].get(jk)

        if event == "pipeline_completed" or event == "pipeline_failed":
            _pipeline_state["running"] = False
        elif event == "issue_started":
            if job:
                job["status"] = "running"
                job["started_at"] = timestamp
        elif event == "started":
            if job:
                job["status"] = "running"
                job["phase"] = phase
        elif event == "completed":
            if job:
                job["phase"] = phase
                # Only mark completed if this is the issue_completed event
                # Individual phase completions just update the phase
        elif event == "failed":
            if job:
                job["phase"] = phase
                job["error"] = payload.get("error")
        elif event == "issue_completed":
            if job:
                job["status"] = "completed"
                job["completed_at"] = timestamp
        elif event == "skipped":
            if job:
                job["phase"] = phase

    _broadcast_sse(payload)


def _get_queue_snapshot() -> dict:
    """Return a snapshot of the full queue state from memory."""
    with _state_lock:
        manifest = _pipeline_state["manifest"]
        jobs_list = sorted(
            _pipeline_state["jobs"].values(),
            key=lambda j: (j["key"], j["model"]),
        )
        counts = {"pending": 0, "running": 0, "completed": 0, "failed": 0}
        for j in jobs_list:
            s = j["status"]
            if s in counts:
                counts[s] += 1

        # Per-model breakdown
        model_counts: dict[str, dict[str, int]] = {}
        for j in jobs_list:
            m = j["model"]
            if m not in model_counts:
                model_counts[m] = {"pending": 0, "running": 0, "completed": 0, "failed": 0}
            s = j["status"]
            if s in model_counts[m]:
                model_counts[m][s] += 1

        return {
            "running": _pipeline_state["running"],
            "manifest": manifest,
            "total_jobs": len(jobs_list),
            "counts": counts,
            "model_counts": model_counts,
            "jobs": jobs_list,
        }


def _normalize_extra_env(value):
    """Accept extra_env as an object or JSON object string (possibly multi-wrapped)."""
    if value in (None, ""):
        return {}
    for _ in range(5):
        if not isinstance(value, str):
            break
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("extra_env must be a JSON object string") from exc
    if not isinstance(value, dict):
        raise ValueError("extra_env must be an object")
    normalized = {}
    for key, item in value.items():
        if not isinstance(key, str) or not key:
            raise ValueError("extra_env keys must be non-empty strings")
        normalized[key] = "" if item is None else str(item)
    return normalized

# ---------------------------------------------------------------------------
# Flask app factory
# ---------------------------------------------------------------------------

def get_breadboard_domain() -> str:
    domain = os.getenv("BREADBOARD_DOMAIN", "local").strip().strip(".")
    return domain or "local"


def get_service_urls(domain: str | None = None) -> dict[str, str]:
    dom = (domain or get_breadboard_domain()).lstrip(".")
    return {
        "mlflow": os.getenv("MLFLOW_UI_URL", f"http://mlflow.{dom}").rstrip("/"),
        "markovd": os.getenv("MARKOVD_UI_URL", f"http://markovd.{dom}").rstrip("/"),
        "github": os.getenv("GITHUB_UI_URL", f"https://github.{dom}").rstrip("/"),
        "gitlab": os.getenv("GITLAB_UI_URL", f"https://gitlab.{dom}").rstrip("/"),
        "jira": os.getenv("JIRA_UI_URL", f"https://jira.{dom}").rstrip("/"),
        "observatory": os.getenv("OBSERVATORY_UI_URL", f"https://observatory.{dom}").rstrip("/"),
        "fullsend": os.getenv("FULLSEND_UI_URL", f"https://fullsend.{dom}").rstrip("/"),
        "orgpulse": os.getenv("ORGPULSE_UI_URL", f"https://orgpulse.{dom}").rstrip("/"),
        "relay": os.getenv("RELAY_UI_URL", f"https://relay.{dom}").rstrip("/"),
        "hooksink_admin": os.getenv("HOOKSINK_ADMIN_UI_URL", f"https://hooksink-admin.{dom}").rstrip("/"),
    }


def create_app() -> Flask:
    """Create and configure the Flask application."""
    app = Flask(
        __name__,
        static_folder=os.path.join(os.path.dirname(__file__), "static"),
    )
    app.jinja_loader = FileSystemLoader(
        os.path.join(os.path.dirname(__file__), "templates")
    )

    @app.context_processor
    def inject_domain_context():
        return {
            "breadboard_domain": get_breadboard_domain(),
            "service_urls": get_service_urls(),
        }

    @app.route("/healthz")
    def healthz():
        return "ok", 200

    @app.route("/")
    def dashboard():
        return render_template("dashboard.html")

        # Legacy pipeline artifact dashboard data is retained below for the
        # detail routes and API compatibility while the landing page uses the
        # live cross-emulator ticket browser above.
        issues = load_all_issues()

        # Flatten issues into one row per model
        rows = []
        for issue in issues:
            models = issue.get("models", {})
            if models:
                for mid, mdata in models.items():
                    row = {**issue}
                    row["model"] = mid
                    row["completeness"] = mdata.get("completeness")
                    row["context_map"] = mdata.get("context_map")
                    row["fix_attempt"] = mdata.get("fix_attempt")
                    row["test_plan"] = mdata.get("test_plan")
                    row["write_test"] = mdata.get("write_test")
                    rows.append(row)
            else:
                row = {**issue, "model": ""}
                rows.append(row)

        # Extract test-context helpfulness rating from last validation iteration
        _rank = {"none": 0, "low": 1, "medium": 2, "high": 3}
        for row in rows:
            fa = row.get("fix_attempt")
            if fa and fa.get("validation"):
                last_iter = fa["validation"][-1]
                ratings = [
                    vr["test_context_helpfulness"]["rating"]
                    for vr in last_iter.get("results", [])
                    if vr.get("test_context_helpfulness", {}).get("rating")
                ]
                # Use the worst (lowest) rating across repos
                row["test_context_rating"] = (
                    min(ratings, key=lambda r: _rank.get(r, -1)) if ratings else ""
                )
            else:
                row["test_context_rating"] = ""

        # Summarise per-component arch-doc and source-checkout availability
        for row in rows:
            cm = row.get("context_map")
            entries = cm.get("context_entries", []) if cm else []
            if entries:
                has_arch = [e.get("architecture_doc", "not found") != "not found" for e in entries]
                has_src = [e.get("source_checkout", "not found") != "not found" for e in entries]
                row["arch_docs"] = "all" if all(has_arch) else ("partial" if any(has_arch) else "none")
                row["src_code"] = "all" if all(has_src) else ("partial" if any(has_src) else "none")
            else:
                row["arch_docs"] = ""
                row["src_code"] = ""

        model_names = sorted({r["model"] for r in rows if r["model"]})

        # Collect unique filter values
        statuses = sorted({r["status"] for r in rows})
        triages = sorted({
            r["completeness"]["triage_recommendation"]
            for r in rows if r.get("completeness") and "triage_recommendation" in r["completeness"]
        })
        issue_types = sorted({
            r["completeness"]["issue_type_assessment"]["classified_type"]
            for r in rows
            if r.get("completeness") and r["completeness"].get("issue_type_assessment")
        })
        context_ratings = sorted({
            r["context_map"]["overall_rating"]
            for r in rows if r.get("context_map") and "overall_rating" in r["context_map"]
        })
        components = sorted({
            c for r in rows for c in r.get("components", []) if c
        })
        fix_recommendations = sorted({
            r["fix_attempt"]["recommendation"]
            for r in rows if r.get("fix_attempt") and r["fix_attempt"].get("recommendation")
        })
        test_context_ratings = sorted({
            r["test_context_rating"]
            for r in rows if r["test_context_rating"]
        })
        arch_docs_values = sorted({r["arch_docs"] for r in rows if r["arch_docs"]})
        src_code_values = sorted({r["src_code"] for r in rows if r["src_code"]})
        write_test_decisions = sorted({
            r["write_test"]["decision"]
            for r in rows if r.get("write_test") and r["write_test"].get("decision")
        })

        # --- RFE data ---
        rfe_issues = load_rfe_issues()
        rfe_statuses = sorted({r.get("status", "") for r in rfe_issues if r.get("status")})
        rfe_priorities = sorted({r.get("priority", "") for r in rfe_issues if r.get("priority")})
        rfe_recommendations = sorted({
            r["review"]["recommendation"]
            for r in rfe_issues if r.get("review") and r["review"].get("recommendation")
        })

        # --- Strategy data ---
        strat_issues = load_strat_issues()
        strat_statuses = sorted({s.get("status", "") for s in strat_issues if s.get("status")})
        strat_priorities = sorted({s.get("priority", "") for s in strat_issues if s.get("priority")})
        strat_recommendations = sorted({
            s["review"]["recommendation"]
            for s in strat_issues if s.get("review") and s["review"].get("recommendation")
        })

        # --- Epic data ---
        epic_issues = load_epic_issues()
        epic_statuses = sorted({e.get("status", "") for e in epic_issues if e.get("status")})
        epic_strat_keys = sorted({e.get("strat_key", "") for e in epic_issues if e.get("strat_key")})

        # --- Build unified all-issues list ---
        all_issues = []

        # Bugs: deduplicate by issue key (one row per issue, not per model)
        seen_bug_keys = set()
        for row in rows:
            k = row["key"]
            if k in seen_bug_keys:
                continue
            seen_bug_keys.add(k)
            comp = row.get("completeness")
            score = comp.get("overall_score", -1) if comp else -1
            rec = ""
            fa = row.get("fix_attempt")
            if fa:
                rec = fa.get("recommendation", "")
            all_issues.append({
                "type": "bug",
                "key": k,
                "title": row.get("summary", ""),
                "status": row.get("status", ""),
                "priority": row.get("priority", ""),
                "quality_score": score,
                "quality_display": str(score) if score >= 0 else "\u2014",
                "quality_class": (
                    "score-red" if score < 40 else ("score-yellow" if score < 80 else "score-green")
                ) if score >= 0 else "",
                "recommendation": rec,
                "security_verdict": "",
                "attention": bool(comp and comp.get("triage_recommendation")),
                "detail_url": f"/issue/{k}",
            })

        # RFEs
        for rfe in rfe_issues:
            rev = rfe.get("review")
            score = rev.get("score", -1) if rev else -1
            all_issues.append({
                "type": "rfe",
                "key": rfe["key"],
                "title": rfe.get("title", ""),
                "status": rfe.get("status", ""),
                "priority": rfe.get("priority", ""),
                "quality_score": score,
                "quality_display": f"{score}/10" if score >= 0 else "\u2014",
                "quality_class": (
                    "score-red" if score < 5 else ("score-yellow" if score < 8 else "score-green")
                ) if score >= 0 else "",
                "recommendation": rev.get("recommendation", "") if rev else "",
                "security_verdict": "",
                "attention": bool(rev and rev.get("needs_attention")),
                "detail_url": f"/rfe/{rfe['key']}",
            })

        # Strategies
        for st in strat_issues:
            rev = st.get("review")
            sec = st.get("security")
            verdict = sec.get("verdict", "") if sec else ""
            # Attention if any reviewer says reject OR security verdict is CONCERNS or FAIL
            attention = False
            if rev and rev.get("reviewers"):
                attention = any(v == "reject" for v in rev["reviewers"].values())
            if verdict.upper() in ("CONCERNS", "FAIL", "CONCERNS_CRITICAL"):
                attention = True
            all_issues.append({
                "type": "strategy",
                "key": st["key"],
                "title": st.get("title", ""),
                "status": st.get("status", ""),
                "priority": st.get("priority", ""),
                "quality_score": -1,
                "quality_display": rev.get("recommendation", "\u2014") if rev else "\u2014",
                "quality_class": "",
                "recommendation": rev.get("recommendation", "") if rev else "",
                "security_verdict": verdict.upper() if verdict else "",
                "attention": attention,
                "detail_url": f"/strat/{st['key']}",
            })

        # Epics
        for ep in epic_issues:
            score = ep.get("codegen_score")
            all_issues.append({
                "type": "epic",
                "key": ep["key"],
                "title": ep.get("title", ""),
                "status": ep.get("status", ""),
                "priority": "",
                "quality_score": score if score is not None else -1,
                "quality_display": f"{score:.1f}" if score is not None else "—",
                "quality_class": (
                    "score-red" if score < 5 else ("score-yellow" if score < 8 else "score-green")
                ) if score is not None else "",
                "recommendation": ep.get("codegen_verdict", ""),
                "security_verdict": "",
                "attention": ep.get("codegen_verdict") == "fail",
                "detail_url": f"/strat/{ep.get('strat_key', '')}",
            })

        all_statuses = sorted({i["status"] for i in all_issues if i["status"]})
        all_priorities = sorted({i["priority"] for i in all_issues if i["priority"]})

        return render_template(
            "dashboard.html",
            rows=rows,
            model_names=model_names,
            statuses=statuses,
            triages=triages,
            issue_types=issue_types,
            context_ratings=context_ratings,
            components=components,
            fix_recommendations=fix_recommendations,
            test_context_ratings=test_context_ratings,
            arch_docs_values=arch_docs_values,
            src_code_values=src_code_values,
            write_test_decisions=write_test_decisions,
            rfe_issues=rfe_issues,
            rfe_statuses=rfe_statuses,
            rfe_priorities=rfe_priorities,
            rfe_recommendations=rfe_recommendations,
            strat_issues=strat_issues,
            strat_statuses=strat_statuses,
            strat_priorities=strat_priorities,
            strat_recommendations=strat_recommendations,
            epic_issues=epic_issues,
            epic_statuses=epic_statuses,
            epic_strat_keys=epic_strat_keys,
            all_issues=all_issues,
            all_statuses=all_statuses,
            all_priorities=all_priorities,
        )

    @app.route("/issue/<key>")
    def issue_detail(key):
        issue = load_single_issue(key)
        if issue is None:
            abort(404)

        # Model selection: use ?model= query param or first available
        available_models = discover_models(key)
        selected_model = request.args.get("model")
        if selected_model and selected_model in available_models:
            # Flatten selected model's data to top-level keys
            mdata = issue.get("models", {}).get(selected_model, {})
            if mdata:
                issue["completeness"] = mdata.get("completeness", issue.get("completeness"))
                issue["context_map"] = mdata.get("context_map", issue.get("context_map"))
                issue["fix_attempt"] = mdata.get("fix_attempt", issue.get("fix_attempt"))
                issue["test_plan"] = mdata.get("test_plan", issue.get("test_plan"))
                issue["write_test"] = mdata.get("write_test", issue.get("write_test"))
        elif available_models:
            selected_model = available_models[0]

        return render_template(
            "detail.html", issue=issue,
            available_models=available_models,
            selected_model=selected_model or "",
        )

    @app.route("/rfe/<key>")
    def rfe_detail(key):
        rfe = load_single_rfe(key)
        if rfe is None:
            abort(404)
        return render_template("rfe_detail.html", rfe=rfe)

    @app.route("/strat/<key>")
    def strat_detail(key):
        strat = load_single_strat(key)
        if strat is None:
            abort(404)
        return render_template("strat_detail.html", strat=strat)

    @app.route("/system-status")
    def system_status():
        return render_template("settings.html", **_system_status())

    @app.route("/settings")
    def settings_legacy_redirect():
        return redirect("/system-status", code=308)

    @app.route("/admin")
    def admin():
        return render_template("admin.html")

    @app.route("/jobs")
    def jobs():
        from src.cli.skill_config import list_skills
        return render_template(
            "jobs.html", k8s_available=EXECUTION_AVAILABLE,
            openshell_available=OPEN_SHELL_AVAILABLE, skills=list_skills()
        )

    def eval_profile_config(key="strat"):
        import re
        from src.dashboard.eval_profiles import get_profile
        from src.dashboard.strat_comparison import select_cases, validate_spec

        try:
            recipe = get_profile(key)
            prefix = f"BREADBOARD_{key.upper()}"
            image = os.getenv(f"{prefix}_ADAPTER_IMAGE", os.getenv("BREADBOARD_STRAT_ADAPTER_IMAGE", ""))
            secret = os.getenv(f"{prefix}_RELAY_SECRET", "")
            if not re.fullmatch(r"[a-zA-Z0-9._:/-]+@sha256:[a-f0-9]{64}", image) or not secret:
                return None
            profile = json.loads(os.getenv(f"{prefix}_PROFILE", "{}"))
            if key == "standalone":
                from src.dashboard.strat_comparison import CUSTOM_CASE_ID

                return image, secret, {"profile": key, "config": recipe.config,
                    "cases": [CUSTOM_CASE_ID], "skill_model": profile["skill_model"],
                    "judge_model": profile["judge_model"]}
            keys = (*recipe.pins, "config", "skill_model", "subagent_model", "judge_model", "cases")
            catalog = profile.get("case_catalog")
            profile = {field: profile[field] for field in keys}
            if catalog is not None:
                profile["case_catalog"] = catalog
            select_cases(profile)
            if key != "strat":
                profile["profile"] = key
            validate_spec({**profile, "base": "a" * 40, "candidate": "b" * 40})
        except (ValueError, TypeError, KeyError):
            return None
        return image, secret, profile

    def strat_artifact_root():
        return Path(app.config.get("STRAT_ARTIFACT_ROOT", "/app/artifacts/strat-comparisons"))

    def load_eval_report(run_id):
        from src.dashboard.strat_comparison import RUN_ID

        if not RUN_ID.fullmatch(run_id):
            abort(404)
        try:
            return json.loads((strat_artifact_root() / run_id / "comparison.json").read_text())
        except FileNotFoundError:
            abort(404)

    def recent_eval_comparisons():
        from src.dashboard.eval_profiles import get_profile
        from src.dashboard.strat_comparison import RUN_ID

        rows = []
        for path in strat_artifact_root().glob("strat-*/comparison.json"):
            try:
                run_id = path.parent.name
                if not RUN_ID.fullmatch(run_id):
                    continue
                report = json.loads(path.read_text())
                spec = report["spec"]
                profile = get_profile(spec.get("profile", "strat")).label
                rows.append({
                    "id": run_id, "profile": profile, "drafts": spec.get("mode") == "drafts",
                    "pr": spec.get("pr"), "count": len(spec["cases"]),
                    "stage": report["stage"], "verdict": report.get("verdict"),
                    "updated": datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc).isoformat(timespec="seconds"),
                })
            except (OSError, ValueError, TypeError, KeyError):
                continue
        return sorted(rows, key=lambda row: row["updated"], reverse=True)

    @app.route("/evals")
    def evals():
        from src.dashboard.eval_profiles import PROFILES
        from src.dashboard.strat_comparison import RUN_ID

        selected = request.args.get("profile", "strat")
        if selected not in PROFILES:
            selected = "strat"
        reports = sorted(
            (path.name for path in strat_artifact_root().glob("strat-*")
             if RUN_ID.fullmatch(path.name) and (path / "comparison.json").is_file()),
            key=lambda name: (strat_artifact_root() / name).stat().st_mtime, reverse=True,
        )[:20]
        mode = request.args.get("mode", "pr")
        configured = eval_profile_config("standalone" if mode == "drafts" else selected)
        from src.dashboard.strat_comparison import select_cases

        profile = configured[2] if configured and K8S_AVAILABLE else None
        selected_cases = profile["cases"] if profile else []
        case_notice = ""
        if profile and "case" in request.args:
            try:
                selected_cases = select_cases(profile, request.args.getlist("case"))["cases"]
            except ValueError:
                selected_cases = []
                case_notice = "The previous selection no longer matches this catalog. Choose cases again."
        return render_template("evals.html", k8s_available=K8S_AVAILABLE,
                               strat_available=bool(configured), strat_reports=reports,
                               eval_profiles=PROFILES, selected_profile=selected,
                               draft_profile=profile, selected_cases=selected_cases,
                               initial_pr=request.args.get("pr", ""), case_notice=case_notice,
                               draft_case_mode="suite" if request.args.get("case") else "custom",
                               comparison_runs=recent_eval_comparisons() if mode == "runs" else [])

    def resolve_eval_pr(pr, key):
        from urllib.request import urlopen
        from src.dashboard.eval_profiles import get_profile

        repository = get_profile(key).repository
        with urlopen(f"https://api.github.com/repos/{repository}/pulls/{pr}",
                     timeout=8) as response:
            data = json.load(response)
        return {"base": data["base"]["sha"], "candidate": data["head"]["sha"]}

    @app.get("/api/evals/strat/preview")
    def strat_preview():
        import re
        from urllib.error import URLError
        from src.dashboard.strat_comparison import select_cases, validate_spec

        key = request.args.get("profile", "strat")
        configured = eval_profile_config(key) if key != "standalone" else None
        if not configured:
            return jsonify(error="The selected comparison profile is not configured"), 503
        pr = request.args.get("pr", "")
        if not re.fullmatch(r"[1-9][0-9]{0,8}", pr):
            return jsonify(error="Enter a PR number for the selected profile"), 400
        try:
            profile = select_cases(configured[2], request.args.getlist("case") if "case" in request.args else None)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        try:
            spec = validate_spec({**profile, "pr": int(pr), **resolve_eval_pr(pr, key)})
        except (URLError, TimeoutError, KeyError, ValueError):
            return jsonify(error="Could not resolve a distinct base and candidate from GitHub"), 502
        return jsonify(spec)

    def queue_strat(spec, image, secret, drafts=None, custom=None):
        import secrets
        from src.dashboard.strat_comparison import publish

        run_id = "strat-" + secrets.token_hex(8)
        output = strat_artifact_root() / run_id
        try:
            output.mkdir(parents=True, exist_ok=False)
            publish(output / "comparison.json", {"stage": "queued", "spec": spec})
            args = {"drafts": drafts} if drafts is not None else {}
            if custom is not None:
                args["custom"] = custom
            get_orchestrator().submit_strat_comparison(run_id, spec, image, secret, **args)
        except Exception:
            # API exception text can echo the Job's input. Do not log it.
            app.logger.error("Could not submit strat comparison %s", run_id)
            if output.is_dir():
                publish(output / "comparison.json", {"stage": "submission failed", "spec": spec})
            return jsonify(error="Could not submit comparison", id=run_id), 503
        return jsonify(id=run_id), 202

    @app.post("/api/evals/strat/drafts")
    def submit_strat_drafts():
        from src.dashboard.strat_comparison import (
            CUSTOM_CASE_ID, custom_case_info, custom_case_payload, draft_digest, draft_payload,
            select_cases, validate_spec,
        )

        key = request.args.get("profile", "strat")
        configured = eval_profile_config(key)
        if not K8S_AVAILABLE or not configured:
            return jsonify(error="The selected comparison profile is not configured"), 503
        image, secret, profile = configured
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Expected two skill drafts"), 400
        if data.get("profile") != profile:
            return jsonify(error="Profile changed. Reload the Evals tab and preview again."), 409
        drafts = data.get("drafts")
        custom = None
        try:
            digests = {arm: draft_digest(body) for arm, body in draft_payload(drafts).items()}
            if data.get("custom_case") is not None:
                if data.get("cases") is not None:
                    raise ValueError("Choose a custom case or existing cases, not both")
                custom = custom_case_payload(data["custom_case"])
                selected = {key: value for key, value in profile.items() if key != "case_catalog"}
                selected.update(cases=[CUSTOM_CASE_ID], custom_case=custom_case_info(custom))
            else:
                selected = select_cases(profile, data.get("cases"))
            revisions = {} if key == "standalone" else dict.fromkeys(("base", "candidate"), profile["definition"])
            spec = validate_spec({**selected, **revisions, "mode": "drafts", "draft_sha256": digests})
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        return queue_strat(spec, image, secret, drafts, custom)

    @app.post("/api/evals/strat")
    def submit_strat_comparison():
        from urllib.error import URLError
        from src.dashboard.strat_comparison import select_cases, validate_spec

        key = request.args.get("profile", "strat")
        configured = eval_profile_config(key) if key != "standalone" else None
        if not K8S_AVAILABLE or not configured:
            return jsonify(error="The selected comparison profile is not configured"), 503
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Expected a comparison spec"), 400
        image, secret, profile = configured
        try:
            profile = select_cases(profile, data.get("cases"))
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        # Require the displayed profile and selected cases to match current operator settings.
        if any(data.get(key) != value for key, value in profile.items()):
            return jsonify(error="Profile changed. Preview the comparison again."), 409
        pr = data.get("pr")
        if type(pr) is not int or not 1 <= pr <= 999999999:
            return jsonify(error="Invalid PR number"), 400
        try:
            spec = validate_spec({**profile, "pr": pr, "base": data.get("base"),
                                  "candidate": data.get("candidate")})
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        try:
            current = resolve_eval_pr(pr, key)
        except (URLError, TimeoutError, KeyError, ValueError):
            return jsonify(error="Could not recheck PR revisions"), 502
        if any(spec[key] != value for key, value in current.items()):
            return jsonify(error="PR moved. Preview the comparison again."), 409
        return queue_strat(spec, image, secret)

    @app.post("/api/evals/comparisons/<run_id>/rerun")
    def rerun_comparison(run_id):
        from src.dashboard.strat_comparison import (
            custom_case_info, draft_digest, draft_payload, select_cases, validate_spec,
        )

        if request.get_json(silent=True) != {"confirmed": True}:
            return jsonify(error="Confirm paid inference before repeating a comparison"), 400
        report = load_eval_report(run_id)
        spec = report["spec"]
        configured = eval_profile_config(spec.get("profile", "strat"))
        if not K8S_AVAILABLE or not configured:
            return jsonify(error="The original comparison profile is not configured"), 503
        image, secret, profile = configured
        orch = get_orchestrator()
        if report["stage"] not in ("finished", "submission failed"):
            status = orch.get_job_status(run_id)
            if str(status.get("status", "")).lower() not in ("failed", "completed"):
                return jsonify(error="Wait until the original run finishes before repeating it"), 409

        drafts = custom = None
        try:
            validate_spec(spec)
            if "custom_case" in spec:
                expected = {key: value for key, value in profile.items() if key not in ("case_catalog", "cases")}
            else:
                expected = select_cases(profile, spec["cases"])
                # Catalog size is report context, not an execution input.
                expected.pop("catalog_size", None)
            if any(spec.get(key) != value for key, value in expected.items()):
                raise ValueError("Profile changed")
        except (ValueError, KeyError):
            return jsonify(error="The original profile or case pins changed. Start a new comparison."), 409
        if spec.get("mode") == "drafts":
            try:
                drafts, custom = orch.strat_rerun_inputs(run_id, spec)
                if {arm: draft_digest(body) for arm, body in draft_payload(drafts).items()} != spec["draft_sha256"]:
                    raise ValueError("Original draft digests do not match")
                if "custom_case" in spec and custom_case_info(custom) != spec["custom_case"]:
                    raise ValueError("Original case digest does not match")
            except Exception:
                return jsonify(error="The original draft inputs are no longer available. Paste them again."), 410
        return queue_strat(spec, image, secret, drafts, custom)

    def eval_report_status(run_id, report):
        if K8S_AVAILABLE and report["stage"] in ("queued", "running base", "running candidate"):
            try:
                status = get_orchestrator().get_job_status(run_id)
                if str(status.get("status", "")).lower() in ("failed", "completed"):
                    report = {**report, "stage": "job ended without a report", "verdict": "incomplete"}
            except Exception:
                app.logger.debug("Could not read comparison job status", exc_info=True)
        return report

    @app.get("/api/evals/comparisons/<run_id>/progress")
    def eval_comparison_progress(run_id):
        from src.dashboard.eval_progress import read_events

        report = eval_report_status(run_id, load_eval_report(run_id))
        events = read_events(strat_artifact_root() / run_id / "progress.jsonl")
        stage = report["stage"]
        terminal = stage in ("finished", "submission failed", "job ended without a report")
        if not events:
            # Old jobs cannot emit structured events. Never expose raw pod
            # logs here, since those can contain drafts or model responses.
            message = {
                "queued": "Waiting for the comparison worker",
                "running base": "A · Baseline is running",
                "running candidate": "B · Candidate is running",
                "finished": ("Comparison finished without complete measurements"
                             if report.get("verdict") == "incomplete" else "Comparison report saved"),
                "submission failed": "The comparison could not be submitted",
                "job ended without a report": "The job ended without a report",
            }.get(stage, "Waiting for progress")
            events = [{"at": None, "message": message}]
        response = jsonify(stage=stage, terminal=terminal, events=events)
        response.headers["Cache-Control"] = "no-store"
        return response

    def comparison_relay_telemetry(run_id, report):
        from src.dashboard.eval_relay import read_telemetry

        if not report.get("relay_tagged"):
            return {"status": "untagged"}
        if not K8S_AVAILABLE:
            return {"status": "unavailable"}
        try:
            data = read_telemetry(get_orchestrator().eval_relay_reader(), run_id,
                                  report["spec"].get("profile", "strat"))
            return {**data, "status": "available" if data["correlated"] else "waiting"}
        except Exception:
            # Keep upstream details and credentials out of dashboard errors.
            return {"status": "unavailable"}

    @app.get("/api/evals/comparisons/<run_id>/relay")
    def eval_comparison_relay(run_id):
        report = load_eval_report(run_id)
        response = jsonify(comparison_relay_telemetry(run_id, report))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/evals/strat/<run_id>")
    def strat_comparison_report(run_id):
        report = eval_report_status(run_id, load_eval_report(run_id))
        if request.args.get("download") == "1":
            response = jsonify({**report, "relay": comparison_relay_telemetry(run_id, report)})
            response.headers["Content-Disposition"] = f'attachment; filename="{run_id}.json"'
            return response
        from src.dashboard.eval_profiles import get_profile

        profile_key = report["spec"].get("profile", "strat")
        from urllib.parse import urlencode

        is_draft = report["spec"].get("mode") == "drafts"
        repeat_mode = ("drafts" if profile_key == "standalone" else "repo-drafts") if is_draft else "pr"
        repeat = {"profile": profile_key, "mode": repeat_mode, "case": report["spec"]["cases"]}
        if report["spec"].get("custom_case"):
            repeat.pop("case")
        if not is_draft:
            repeat["pr"] = report["spec"]["pr"]
        return render_template("strat_comparison.html", report=report, run_id=run_id,
                               repeat_url=url_for("evals") + "?" + urlencode(repeat, doseq=True),
                               repeat_mode=repeat_mode,
                               profile_name=get_profile(profile_key).label, profile_key=profile_key)

    @app.route("/files")
    def files():
        return render_template("files.html")

    @app.route("/api/issues")
    def api_issues():
        issues = load_all_issues()
        return jsonify(issues)

    @app.route("/api/tickets")
    def api_tickets():
        page = max(1, request.args.get("page", 1, type=int))
        page_size = min(100, max(1, request.args.get("page_size", 50, type=int)))
        result = TicketAggregator().collect(
            query=request.args.get("q", ""),
            source=request.args.get("source", ""),
            type_name=request.args.get("type", ""),
            category=request.args.get("category", ""),
            state=request.args.get("state", ""),
            label=request.args.get("label", ""),
            project=request.args.get("project", ""),
        )
        total = len(result.tickets)
        start = (page - 1) * page_size
        end = start + page_size
        return jsonify({
            "tickets": result.tickets[start:end],
            "page": page,
            "page_size": page_size,
            "total": total,
            "pages": (total + page_size - 1) // page_size,
            "errors": result.errors,
            "not_deployed": result.not_deployed,
        })

    @app.route("/api/rfes")
    def api_rfes():
        return jsonify(load_rfe_issues())

    @app.route("/api/strategies")
    def api_strategies():
        return jsonify(load_strat_issues())

    @app.route("/api/mlflow/runs")
    def api_mlflow_runs():
        from src.dashboard.mlflow_client import fetch_all_runs, runs_by_issue
        try:
            issue_key = request.args.get("issue")
            runs = fetch_all_runs()
            if issue_key:
                runs = [r for r in runs if r.get("issue_key") == issue_key]
            grouped = request.args.get("grouped")
            if grouped:
                return jsonify(runs_by_issue(runs))
            return jsonify(runs)
        except Exception as e:
            return jsonify({"error": str(e)}), 502

    @app.route("/api/mlflow/traces")
    def api_mlflow_traces():
        from src.dashboard.mlflow_client import (
            fetch_all_traces, traces_by_issue, traces_for_issue,
        )
        try:
            issue_key = request.args.get("issue")
            if issue_key:
                return jsonify(traces_for_issue(issue_key))
            grouped = request.args.get("grouped")
            if grouped:
                return jsonify(traces_by_issue())
            return jsonify(fetch_all_traces())
        except Exception as e:
            return jsonify({"error": str(e)}), 502

    @app.route("/api/mlflow/clear", methods=["POST"])
    def api_mlflow_clear():
        """Delete all MLflow experiments, runs, and traces."""
        from src.dashboard.mlflow_client import clear_all_data

        results = clear_all_data()
        if results["errors"] and not (results["runs_deleted"] or results["traces_deleted"] or results["experiments_deleted"]):
            return jsonify(results), 502
        return jsonify(results)

    @app.route("/api/mlflow/hard-clear", methods=["POST"])
    def api_mlflow_hard_clear():
        """Hard-delete all MLflow data via SQL exec into the MLflow pod."""
        if not EXECUTION_AVAILABLE:
            return jsonify({"error": "No pipeline execution backend is available"}), 503

        try:
            orchestrator = get_orchestrator()
            result = orchestrator.exec_mlflow_hard_delete()
            return jsonify(result)
        except RuntimeError as e:
            return jsonify({"error": str(e)}), 502
        except Exception as e:
            return jsonify({"error": f"MLflow hard-clear failed: {e}"}), 500

    @app.route("/api/pipeline/status")
    def api_pipeline_status():
        return jsonify(load_pipeline_status())

    @app.route("/api/pipeline/queue")
    def api_pipeline_queue():
        return jsonify(_get_queue_snapshot())

    @app.route("/api/events/push", methods=["POST"])
    def api_events_push():
        payload = request.get_json(force=True)
        if not payload:
            return jsonify({"error": "empty payload"}), 400
        msg_type = payload.get("type", "event")
        if msg_type == "manifest":
            _handle_manifest(payload)
        else:
            _handle_event(payload)
        return jsonify({"ok": True})

    @app.route("/api/events")
    def api_events():
        def generate():
            q = queue.Queue(maxsize=1000)
            with _state_lock:
                _pipeline_state["sse_subscribers"].append(q)
                # Replay recent events so the client catches up
                for evt in _pipeline_state["events"]:
                    q.put_nowait(json.dumps(evt))
            try:
                while True:
                    try:
                        msg = q.get(timeout=30)
                        yield f"data: {msg}\n\n"
                    except queue.Empty:
                        # Send keepalive comment to prevent proxy/browser timeout
                        yield ": keepalive\n\n"
            except GeneratorExit:
                with _state_lock:
                    try:
                        _pipeline_state["sse_subscribers"].remove(q)
                    except ValueError:
                        pass

        return Response(
            generate(),
            mimetype="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    @app.route("/api/fullsend/onboard", methods=["POST"])
    def api_fullsend_onboard():
        """Onboard a repository by running Fullsend's own CLI.

        Work package 7. The backend runs `fullsend github setup OWNER/REPO`
        in the runner pod and reports what it did; it does not re-implement
        any of it, which keeps Fullsend's pull-request review step in the loop
        and stops the dashboard drifting from the CLI.

        Who may start onboarding: this dashboard has no user model, so the
        gate is the deployment rather than the request — the operation needs a
        credential the backend holds and the browser never sees. That is
        recorded as the current answer to the plan's "define who may start
        onboarding", not as the finished one.
        """
        from src.dashboard.fullsend_onboarding import (
            OnboardingError,
            onboard_repository,
        )

        data = request.get_json(silent=True) or {}
        repository = str(data.get("repository", "")).strip()
        if not repository:
            return jsonify({"error": "repository is required, as OWNER/REPO"}), 400

        try:
            result = onboard_repository(repository)
        except OnboardingError as exc:
            # A refusal the caller can act on: a bad name, a missing
            # credential, an unreachable forge.
            return jsonify({"error": str(exc), "repository": repository}), 400
        except Exception as exc:  # noqa: BLE001 - surface, do not swallow
            return jsonify({
                "error": f"onboarding failed: {exc}",
                "repository": repository,
            }), 500

        payload = result.as_dict()
        # "failed" is a real answer, not a transport error: the command ran
        # and its output is the useful part, so it is returned with 200 and
        # the status field carries the verdict.
        return jsonify(payload)

    @app.route("/api/workspace/reset", methods=["POST"])
    def api_reset_workspace():
        """Delete model workspace directories for selected issue*model pairs."""
        data = request.get_json()
        pairs = data.get("pairs", [])
        results = []
        for pair in pairs:
            key, mid = pair["key"], pair["model"]
            ws = model_workspace(key, mid)
            if ws.exists():
                # Ensure all dirs are writable so rmtree can descend and delete.
                # Skip broken symlinks and other non-existent entries.
                for dirpath, dirnames, filenames in os.walk(ws):
                    try:
                        os.chmod(dirpath, stat.S_IRWXU)
                    except (FileNotFoundError, OSError):
                        pass
                    for fn in filenames:
                        try:
                            os.chmod(os.path.join(dirpath, fn), stat.S_IWUSR | stat.S_IRUSR)
                        except (FileNotFoundError, OSError):
                            pass
                shutil.rmtree(ws)
                results.append({"key": key, "model": mid, "status": "deleted"})
            else:
                results.append({"key": key, "model": mid, "status": "not_found"})
        return jsonify({"results": results})

    @app.route("/api/volumes/clear", methods=["POST"])
    def api_clear_volumes():
        """Clear contents of shared data volumes.

        Accepts ``"mode": "job"`` (default) to launch a K8s cleanup Job, or
        ``"mode": "local"`` to delete in-process.  Falls back to local
        automatically when K8s is unavailable.
        """
        data = request.get_json()
        requested = data.get("volumes", [])
        if not requested:
            return jsonify({"error": "No volumes specified"}), 400

        mode = data.get("mode", "job")

        if mode == "job" and K8S_AVAILABLE:
            try:
                orchestrator = get_orchestrator()
                job = orchestrator.submit_cleanup_job(requested)
                return jsonify({
                    "mode": "job",
                    "job_name": job.metadata.name,
                    "status": "pending",
                })
            except ValueError as e:
                return jsonify({"error": str(e)}), 400
            except Exception as e:
                return jsonify({"error": f"Failed to submit cleanup job: {e}"}), 500

        # Local (in-process) clear
        volume_map = {
            "issues": "/app/issues",
            "workspace": "/app/workspace",
            "logs": "/app/logs",
            "artifacts": "/app/artifacts",
            "job-logs": "/app/artifacts/jobs",
            "strace": "/app/artifacts/strace",
            "apibodies": "/app/artifacts/apibodies",
            "context": "/app/.context",
        }
        results = {}
        errors = []
        for vol in requested:
            path = volume_map.get(vol)
            if not path:
                errors.append(f"Unknown volume: {vol}")
                continue
            p = Path(path)
            if not p.exists():
                results[vol] = {"status": "empty", "deleted": 0}
                continue
            count = 0
            try:
                for child in list(p.iterdir()):
                    if child.is_dir():
                        for dirpath, _dirnames, filenames in os.walk(child):
                            try:
                                os.chmod(dirpath, stat.S_IRWXU)
                            except (FileNotFoundError, OSError):
                                pass
                            for fn in filenames:
                                try:
                                    os.chmod(
                                        os.path.join(dirpath, fn),
                                        stat.S_IWUSR | stat.S_IRUSR,
                                    )
                                except (FileNotFoundError, OSError):
                                    pass
                        shutil.rmtree(child)
                    else:
                        child.unlink()
                    count += 1
                results[vol] = {"status": "cleared", "deleted": count}
            except Exception as e:
                errors.append(f"{vol}: {str(e)}")
                results[vol] = {"status": "error", "deleted": count}
        return jsonify({"mode": "local", "results": results, "errors": errors})

    # =========================================================================
    # K8s Job Management APIs
    # =========================================================================

    @app.route("/api/jobs/submit", methods=["POST"])
    def api_submit_job():
        """Submit a new pipeline job to K8s.

        POST body (registered skill):
        {
          "command": "bug-completeness",
          "args": {
            "issue": "RHOAIENG-37036",
            "model": "opus",
            "runner": "cli",
            "force": true
          }
        }

        POST body (ad-hoc FQN):
        {
          "fqn": "github.local/org/repo@branch:skill-name",
          "args": { ... }
        }

        POST body (raw prompt with custom plugins):
        {
          "args": {
            "prompt": "/unit-convert Convert 100 degrees",
            "registries": ["github.local/experiment/experiment-registry@main"],
            "plugins": ["metric-converter", "imperial-converter"],
            "model": "opus"
          }
        }

        POST body (script entrypoint: the usual job setup, then a script):
        {
          "script": {
            "path": "var/benchmarks/strat-workflow/scripts/run-workflow.sh",
            "args": ["RHAIRFE-1"],
            "repo": "https://github.com/jctanner/breadboard",
            "ref": "<40-character commit>"
          },
          "args": {"model": "claude-haiku-5-5", "mlflow_experiment": "..."}
        }
        Without repo and ref, the path must be under var/benchmarks/ in the
        image. args.mlflow_experiment overrides the experiment name for any
        job type.

        Returns:
        {
          "job_name": "bug-completeness-rhoaieng-37036-opus-1234",
          "status": "pending"
        }
        """
        if not EXECUTION_AVAILABLE:
            return jsonify({"error": "No pipeline execution backend is available"}), 503

        try:
            from src.cli.skill_config import parse_fqn

            data = request.get_json()
            fqn = data.get("fqn", "").strip()
            phase = data.get("command", "").strip()
            args = data.get("args", {})
            if not isinstance(args, dict):
                return jsonify({"error": "args must be an object"}), 400
            execution = data.get("execution", args.pop("execution", "kubernetes"))
            if execution not in ("kubernetes", "openshell"):
                return jsonify({"error": "execution must be kubernetes or openshell"}), 400
            if execution == "openshell" and not OPEN_SHELL_AVAILABLE:
                return jsonify({"error": "OpenShell execution is not available"}), 503
            if execution == "kubernetes" and not K8S_AVAILABLE:
                return jsonify({"error": "Kubernetes execution is not available"}), 503

            try:
                args["extra_env"] = _normalize_extra_env(args.get("extra_env"))
            except ValueError as e:
                return jsonify({"error": str(e)}), 400

            issue_key = args.get("issue", "")
            model = args.get("model", "opus")
            runner = args.get("runner", "cli")
            harness = args.get("harness", "claude-code")
            prompt = args.get("prompt")

            # Validate new optional fields
            registries = args.get("registries")
            if registries is not None:
                if not isinstance(registries, list) or not all(isinstance(r, str) for r in registries):
                    return jsonify({"error": "registries must be a list of strings"}), 400

            plugins = args.get("plugins")
            if plugins is not None:
                if not isinstance(plugins, list) or not all(isinstance(p, str) for p in plugins):
                    return jsonify({"error": "plugins must be a list of strings"}), 400

            if prompt is not None and (not isinstance(prompt, str) or not prompt.strip()):
                return jsonify({"error": "prompt must be a non-empty string"}), 400

            if args.get("skill_load_mode") not in (None, "auto", "plugin", "skill"):
                return jsonify({"error": f"Invalid skill_load_mode: {args['skill_load_mode']}. Must be auto, plugin, or skill"}), 400

            mlflow_experiment = args.get("mlflow_experiment")
            if mlflow_experiment is not None:
                if not isinstance(mlflow_experiment, str) or not mlflow_experiment.strip() or len(mlflow_experiment) > 250:
                    return jsonify({"error": "mlflow_experiment must be a non-empty string of at most 250 characters"}), 400
                args["mlflow_experiment"] = mlflow_experiment.strip()

            script = data.get("script")
            if script is not None:
                from src.dashboard.job_scripts import normalize_script_spec, script_phase
                if fqn or phase or prompt:
                    return jsonify({"error": "script cannot be combined with command, fqn or prompt"}), 400
                if execution != "kubernetes":
                    return jsonify({"error": "script jobs run only on Kubernetes"}), 400
                try:
                    args["script"] = normalize_script_spec(script)
                except ValueError as e:
                    return jsonify({"error": str(e)}), 400
                phase = script_phase(args["script"])
            elif fqn:
                parsed = parse_fqn(fqn)
                if not parsed:
                    return jsonify({"error": f"Invalid FQN format: {fqn}. Expected: host/owner/repo@ref:skill-name"}), 400
                phase = parsed["skill"]
            elif phase:
                parsed = parse_fqn(phase)
                if parsed:
                    fqn = phase
                    phase = parsed["skill"]
            elif prompt:
                phase = "prompt"
            else:
                return jsonify({"error": "Missing required field: command, fqn, or prompt"}), 400

            from src.dashboard.job_overrides import validate_job_overrides
            try:
                validate_job_overrides(
                    args, execution=execution, script_job=script is not None,
                    relay_routed=bool(os.environ.get("PIPELINE_MODEL_RELAY_URL")),
                )
            except ValueError as e:
                return jsonify({"error": str(e)}), 400

            orchestrator = get_openshell_orchestrator() if execution == "openshell" else get_orchestrator()
            job = orchestrator.submit_phase_job(
                phase, issue_key, model, runner, args,
                fqn=fqn or None,
                harness=harness,
            )

            return jsonify({
                "job_name": job["name"] if execution == "openshell" else job.metadata.name,
                "status": "pending"
            })
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/jobs")
    def api_list_jobs():
        """List all pipeline jobs with optional filters.

        Query params:
        - phase: Filter by phase name
        - status: Filter by status (pending|running|completed|failed)

        Returns:
        [{
          "name": "bug-completeness-rhoaieng-37036-opus-1234",
          "phase": "bug-completeness",
          "issue": "rhoaieng-37036",
          "model": "opus",
          "status": "running",
          "created": "2026-04-16T12:34:56",
          "duration": 45.2
        }, ...]
        """
        if not EXECUTION_AVAILABLE:
            return jsonify({"error": "No pipeline execution backend is available"}), 503

        try:
            phase = request.args.get("phase")
            status = request.args.get("status")

            results = []
            if K8S_AVAILABLE:
                orchestrator = get_orchestrator()
                jobs = orchestrator.list_jobs(phase=phase, status=status)
            else:
                orchestrator = None
                jobs = []

            for job in jobs:
                job_status = orchestrator._get_job_status(job)

                duration = orchestrator._get_job_duration(job)

                results.append({
                    "name": job.metadata.name,
                    "phase": job.metadata.labels.get("phase", ""),
                    "issue": job.metadata.labels.get("issue", ""),
                    "model": (job.metadata.annotations or {}).get("model") or job.metadata.labels.get("model", ""),
                    "runner": job.metadata.labels.get("runner", "cli"),
                    "harness": job.metadata.labels.get("harness", "claude-code"),
                    "status": job_status,
                    "created": job.metadata.creation_timestamp.isoformat() if job.metadata.creation_timestamp else None,
                    "duration": duration,
                    "force": job.metadata.labels.get("force", "false") == "true",
                    "strace": job.metadata.labels.get("strace", "false") == "true",
                    "mlflow": job.metadata.labels.get("mlflow", "true") == "true",
                    "otel": job.metadata.labels.get("otel", "true") == "true",
                    "api_dump": job.metadata.labels.get("api-dump", "true") == "true",
                    "extra_kwargs": (job.metadata.annotations or {}).get("extra_kwargs", ""),
                    "fqn": (job.metadata.annotations or {}).get("fqn", ""),
                    "script": json.loads((job.metadata.annotations or {}).get("script") or "null"),
                    "execution": "kubernetes",
                })

            if OPEN_SHELL_AVAILABLE:
                openshell = get_openshell_orchestrator()
                for job in openshell.list_jobs(phase=phase, status=status):
                    started = datetime.fromisoformat(job["started"]) if job.get("started") else None
                    completed = datetime.fromisoformat(job["completed"]) if job.get("completed") else None
                    results.append({
                        **job,
                        "execution": "openshell",
                        "duration": (completed - started).total_seconds() if started and completed else None,
                    })

            return jsonify(results)
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/jobs/<job_name>")
    def api_get_job_status(job_name):
        """Get detailed status of a specific job."""
        if not EXECUTION_AVAILABLE:
            return jsonify({"error": "No pipeline execution backend is available"}), 503

        try:
            if job_name.startswith("bb-os-"):
                if not OPEN_SHELL_AVAILABLE:
                    return jsonify({"error": "OpenShell execution is not available"}), 503
                status = get_openshell_orchestrator().get_job_status(job_name)
                if "error" not in status:
                    status["execution"] = "openshell"
            else:
                if not K8S_AVAILABLE:
                    return jsonify({"error": "Kubernetes execution is not available"}), 503
                status = get_orchestrator().get_job_status(job_name)
            return jsonify(status)
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/jobs/<job_name>/logs")
    def api_get_job_logs(job_name):
        """Get logs from a job's pod."""
        if not EXECUTION_AVAILABLE:
            return jsonify({"error": "No pipeline execution backend is available"}), 503

        try:
            if job_name.startswith("bb-os-"):
                if not OPEN_SHELL_AVAILABLE:
                    return Response("OpenShell execution is not available", status=503)
                logs = get_openshell_orchestrator().get_job_logs(job_name)
            else:
                if not K8S_AVAILABLE:
                    return Response("Kubernetes execution is not available", status=503)
                logs = get_orchestrator().get_job_logs(job_name)

            if logs is None:
                return "No logs available yet", 404

            return Response(logs, mimetype="text/plain")
        except Exception as e:
            return Response(f"Error: {str(e)}", mimetype="text/plain"), 500

    @app.route("/api/jobs/<job_name>/stop", methods=["POST"])
    def api_stop_job(job_name):
        """Stop a running job by deleting it and its pods."""
        if not EXECUTION_AVAILABLE:
            return jsonify({"error": "No pipeline execution backend is available"}), 503

        try:
            if job_name.startswith("bb-os-"):
                if not OPEN_SHELL_AVAILABLE:
                    return jsonify({"error": "OpenShell execution is not available"}), 503
                stopped = get_openshell_orchestrator().stop_job(job_name)
            else:
                if not K8S_AVAILABLE:
                    return jsonify({"error": "Kubernetes execution is not available"}), 503
                stopped = get_orchestrator().stop_job(job_name)

            if stopped:
                return jsonify({"status": "stopped"})
            else:
                return jsonify({"error": "Job not found or not running"}), 404
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/jobs/<job_name>", methods=["DELETE"])
    def api_delete_job(job_name):
        """Delete a job."""
        if not EXECUTION_AVAILABLE:
            return jsonify({"error": "No pipeline execution backend is available"}), 503

        try:
            if job_name.startswith("bb-os-"):
                if not OPEN_SHELL_AVAILABLE:
                    return jsonify({"error": "OpenShell execution is not available"}), 503
                deleted = get_openshell_orchestrator().delete_job(job_name)
            else:
                if not K8S_AVAILABLE:
                    return jsonify({"error": "Kubernetes execution is not available"}), 503
                deleted = get_orchestrator().delete_job(job_name)

            if deleted:
                return jsonify({"status": "deleted"})
            else:
                return jsonify({"error": "Job not found"}), 404
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/jobs/all", methods=["DELETE"])
    def api_delete_all_jobs():
        """Delete all pipeline jobs and their pods."""
        if not EXECUTION_AVAILABLE:
            return jsonify({"error": "No pipeline execution backend is available"}), 503

        try:
            orchestrator = get_orchestrator() if K8S_AVAILABLE else None
            jobs = orchestrator.list_jobs() if orchestrator else []
            deleted = 0
            errors = []
            for job in jobs:
                try:
                    orchestrator.delete_job(job.metadata.name)
                    deleted += 1
                except Exception as e:
                    errors.append(f"{job.metadata.name}: {e}")

            if OPEN_SHELL_AVAILABLE:
                openshell = get_openshell_orchestrator()
                for job in openshell.list_jobs():
                    try:
                        openshell.delete_job(job["name"])
                        deleted += 1
                    except Exception as e:
                        errors.append(f"{job['name']}: {e}")

            return jsonify({"deleted": deleted, "errors": errors})
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    # =========================================================================
    # Eval Job APIs
    # =========================================================================

    @app.route("/api/evals/submit", methods=["POST"])
    def api_submit_eval():
        """Submit a new eval-harness job to K8s.

        POST body:
        {
          "dataset_fqn": "github.local/opendatahub-io/skills@main:claim-fix-validation",
          "model": "opus",
          "context_ref": "main",
          "context_mode": "files",
          "baseline": "",
          "strace": true,
          "mlflow": true,
          "otel": true,
          "api_dump": true
        }
        """
        if not K8S_AVAILABLE:
            return jsonify({"error": "K8s orchestration not available"}), 503

        try:
            from src.cli.skill_config import parse_fqn

            data = request.get_json()
            dataset_fqn = data.get("dataset_fqn", "").strip()

            if not dataset_fqn:
                return jsonify({"error": "Missing required field: dataset_fqn"}), 400

            parsed = parse_fqn(dataset_fqn)
            if not parsed:
                return jsonify({"error": f"Invalid FQN format: {dataset_fqn}. Expected: host/owner/repo@ref:eval-config"}), 400

            model = data.get("model", "opus")
            context_repo = data.get("context_repo", "https://github.com/opendatahub-io/architecture-context")
            context_ref = data.get("context_ref", "main")
            context_mode = data.get("context_mode", "files")
            baseline = data.get("baseline", "")
            eval_harness = data.get("eval_harness", "https://github.com/opendatahub-io/agent-eval-harness")

            args = {}
            if data.get("image"):
                from src.dashboard.job_overrides import job_image
                try:
                    args["image"] = job_image({"image": data["image"]})
                except ValueError as e:
                    return jsonify({"error": str(e)}), 400
            if data.get("strace"):
                args["strace"] = True
            if data.get("mlflow") is False:
                args["mlflow"] = False
            if data.get("otel") is False:
                args["otel"] = False
            if data.get("api_dump") is False:
                args["api_dump"] = False

            orchestrator = get_orchestrator()
            job = orchestrator.submit_eval_job(
                dataset_fqn, model, context_repo, context_ref, context_mode, baseline, eval_harness, args
            )

            return jsonify({
                "job_name": job.metadata.name,
                "status": "pending",
            })
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/evals")
    def api_list_evals():
        """List all eval jobs."""
        if not K8S_AVAILABLE:
            return jsonify({"error": "K8s orchestration not available"}), 503

        try:
            orchestrator = get_orchestrator()
            jobs = orchestrator.list_eval_jobs()

            results = []
            for job in jobs:
                job_status = orchestrator._get_job_status(job)
                annotations = job.metadata.annotations or {}
                labels = job.metadata.labels or {}

                duration = orchestrator._get_job_duration(job)

                results.append({
                    "name": job.metadata.name,
                    "dataset_fqn": annotations.get("dataset_fqn", ""),
                    "model": annotations.get("model") or labels.get("model", ""),
                    "context_repo": annotations.get("context_repo", ""),
                    "context_ref": annotations.get("context_ref", "main"),
                    "context_mode": annotations.get("context_mode", "files"),
                    "baseline": annotations.get("baseline", ""),
                    "run_id": annotations.get("run_id", ""),
                    "eval_harness": annotations.get("eval_harness", ""),
                    "status": job_status,
                    "created": job.metadata.creation_timestamp.isoformat() if job.metadata.creation_timestamp else None,
                    "duration": duration,
                    "strace": labels.get("strace", "false") == "true",
                    "mlflow": labels.get("mlflow", "true") == "true",
                    "otel": labels.get("otel", "true") == "true",
                    "api_dump": labels.get("api-dump", "true") == "true",
                })

            return jsonify(results)
        except Exception as e:
            return jsonify({"error": str(e)}), 500

    @app.route("/api/observatory/clear", methods=["POST"])
    def api_clear_observatory():
        """Delete all hallucination data from Observatory."""
        import urllib.request
        import urllib.error

        observatory_url = os.getenv(
            "OBSERVATORY_URL",
            "http://observatory.ai-pipeline.svc.cluster.local:8000",
        )
        try:
            req = urllib.request.Request(
                f"{observatory_url}/api/hallucinations/all",
                method="DELETE",
            )
            resp = urllib.request.urlopen(req, timeout=30)
            data = json.loads(resp.read())
            return jsonify(data)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")
            return jsonify({"error": f"Observatory returned {e.code}: {body}"}), 502
        except Exception as e:
            return jsonify({"error": str(e)}), 502

    @app.route("/api/files/list")
    def api_list_files():
        """List files in a directory."""
        path = request.args.get("path", "")

        # Security: only allow browsing within /app directories
        allowed_bases = ["/app/artifacts", "/app/issues", "/app/workspace", "/app/logs", "/app/.context", "/app/tmp"]

        # Resolve path to absolute and check if it's within allowed bases
        try:
            resolved_path = Path(path).resolve()
        except Exception as e:
            return jsonify({"error": f"Invalid path: {e}"}), 400

        # Check if path is within allowed bases
        allowed = any(
            str(resolved_path).startswith(base) or str(resolved_path) == base
            for base in allowed_bases
        )

        if not allowed:
            return jsonify({"error": "Access denied - path outside allowed directories"}), 403

        # Check if directory exists
        if not resolved_path.exists():
            return jsonify({"error": "Directory not found"}), 404

        if not resolved_path.is_dir():
            return jsonify({"error": "Not a directory"}), 400

        # List directory contents
        try:
            entries = []
            for entry in sorted(resolved_path.iterdir(), key=lambda e: (not e.is_dir(), e.name)):
                try:
                    stat_info = entry.stat()
                    entries.append({
                        "name": entry.name,
                        "type": "directory" if entry.is_dir() else "file",
                        "size": stat_info.st_size if entry.is_file() else 0,
                        "modified": datetime.fromtimestamp(stat_info.st_mtime).isoformat(),
                    })
                except (OSError, PermissionError):
                    # Skip entries we can't stat (broken symlinks, permission issues)
                    continue

            return jsonify({
                "path": str(resolved_path),
                "entries": entries
            })
        except PermissionError:
            return jsonify({"error": "Permission denied"}), 403
        except Exception as e:
            return jsonify({"error": f"Error listing directory: {e}"}), 500

    @app.route("/api/files/read")
    def api_read_file():
        """Read file contents."""
        path = request.args.get("path", "")

        # Security: only allow reading within /app directories
        allowed_bases = ["/app/artifacts", "/app/issues", "/app/workspace", "/app/logs", "/app/.context", "/app/tmp"]

        # Resolve path to absolute and check if it's within allowed bases
        try:
            resolved_path = Path(path).resolve()
        except Exception as e:
            return jsonify({"error": f"Invalid path: {e}"}), 400

        # Check if path is within allowed bases
        allowed = any(
            str(resolved_path).startswith(base)
            for base in allowed_bases
        )

        if not allowed:
            return jsonify({"error": "Access denied - path outside allowed directories"}), 403

        # Check if file exists
        if not resolved_path.exists():
            return jsonify({"error": "File not found"}), 404

        if not resolved_path.is_file():
            return jsonify({"error": "Not a file"}), 400

        # Get file info
        try:
            stat_info = resolved_path.stat()
            file_size = stat_info.st_size
            modified = datetime.fromtimestamp(stat_info.st_mtime).isoformat()
        except Exception as e:
            return jsonify({"error": f"Error reading file info: {e}"}), 500

        # Check if binary file (simple heuristic: check for null bytes in first 8KB)
        try:
            with open(resolved_path, 'rb') as f:
                sample = f.read(8192)
                is_binary = b'\x00' in sample

            if is_binary:
                return jsonify({
                    "binary": True,
                    "size": file_size,
                    "modified": modified
                })

            # Read text file (limit to 1MB to prevent memory issues)
            max_size = 1024 * 1024  # 1MB
            if file_size > max_size:
                return jsonify({
                    "error": f"File too large to display ({file_size} bytes, max {max_size} bytes)",
                    "size": file_size,
                    "modified": modified
                }), 400

            with open(resolved_path, 'r', encoding='utf-8', errors='replace') as f:
                content = f.read()

            return jsonify({
                "content": content,
                "size": file_size,
                "modified": modified,
                "binary": False
            })
        except PermissionError:
            return jsonify({"error": "Permission denied"}), 403
        except Exception as e:
            return jsonify({"error": f"Error reading file: {e}"}), 500

    @app.route("/api/files/raw")
    def api_raw_file():
        """Serve a file with its native MIME type."""
        from flask import send_file as flask_send_file

        path = request.args.get("path", "")

        allowed_bases = ["/app/artifacts", "/app/issues", "/app/workspace", "/app/logs", "/app/.context", "/app/tmp"]

        try:
            resolved_path = Path(path).resolve()
        except Exception as e:
            return jsonify({"error": f"Invalid path: {e}"}), 400

        allowed = any(
            str(resolved_path).startswith(base)
            for base in allowed_bases
        )

        if not allowed:
            return jsonify({"error": "Access denied - path outside allowed directories"}), 403

        if not resolved_path.exists() or not resolved_path.is_file():
            return jsonify({"error": "File not found"}), 404

        return flask_send_file(resolved_path)

    return app
