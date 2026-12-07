import json
from unittest.mock import Mock

import pytest

from src.dashboard import strat_comparison as sc
from src.dashboard import webapp


def spec():
    pins = dict.fromkeys(("base", "definition", "harness", "dataset", "rubric", "context", "runner"),
                         "a" * 40)
    return {**pins, "candidate": "b" * 40, "pr": 42, "config": "eval/strat-refine.yaml",
            "cases": ["fixture-1"], "skill_model": "candidate-model",
            "subagent_model": "subagent-model", "judge_model": "fixed-judge"}


def result(score=1, gate=True):
    return {"cases": {"fixture-1": {"scores": dict.fromkeys(sc.DIMENSIONS, score),
                                   "gates": dict.fromkeys(sc.GATES, gate)}},
            "cost_usd": 0.2, "duration_seconds": 10}


@pytest.mark.parametrize(("baseline", "candidate", "verdict"), [
    (result(), result(2), "improved"),
    (result(2), result(), "regressed"),
    (result(), result(2, False), "mixed"),
    (result(), result(), "no observed change"),
    (result(), {}, "incomplete"),
])
def test_paired_verdict(baseline, candidate, verdict):
    report = sc.compare(["fixture-1"], baseline, candidate)
    assert report["verdict"] == verdict
    assert len(report["cases"]) == 1


def test_fixture_adapter_preserves_pins_and_runs_both_arms(tmp_path):
    adapter = tmp_path / "adapter"
    adapter.write_text(
        "#!/usr/bin/env python3\nimport json, sys\n"
        "from pathlib import Path\n"
        "request = json.loads(Path(sys.argv[1]).read_text())\n"
        f"result = {result()!r}\n"
        "result['provenance'] = request\n"
        "Path(sys.argv[2]).write_text(json.dumps(result))\n"
    )
    adapter.chmod(0o755)
    output = tmp_path / "output"
    assert sc.execute(spec(), output, str(adapter)) == 0
    report = json.loads((output / "comparison.json").read_text())
    assert report["verdict"] == "no observed change"
    a, b = [json.loads((output / arm / "request.json").read_text())
            for arm in ("base", "candidate")]
    assert a.pop("target") == "a" * 40
    assert b.pop("target") == "b" * 40
    assert a.pop("arm") == "base"
    assert b.pop("arm") == "candidate"
    assert a == b


def test_failed_adapter_is_not_a_quality_regression(tmp_path):
    assert sc.execute(spec(), tmp_path, "/nonexistent/adapter") == 1
    report = json.loads((tmp_path / "comparison.json").read_text())
    assert report["verdict"] == "incomplete"
    assert set(report["failures"]) == {"base", "candidate"}


def test_preview_submit_and_durable_report(tmp_path, monkeypatch):
    import urllib.request

    sample = spec()
    profile = {k: v for k, v in sample.items() if k not in {"base", "candidate", "pr"}}
    monkeypatch.setenv("BREADBOARD_STRAT_PROFILE", json.dumps(profile))
    monkeypatch.setenv("BREADBOARD_STRAT_ADAPTER_IMAGE", "example.org/adapter@sha256:" + "a" * 64)
    monkeypatch.setenv("BREADBOARD_STRAT_RELAY_SECRET", "strat-relay")
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    k8s = Mock()
    monkeypatch.setattr(webapp, "get_orchestrator", lambda: k8s)
    pr = {"base": {"sha": sample["base"]}, "head": {"sha": sample["candidate"]}}

    def fake_urlopen(url, **kwargs):
        from io import BytesIO

        assert url == "https://api.github.com/repos/fullsend-ai/strat-creator/pulls/42"
        return BytesIO(json.dumps(pr).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    client = app.test_client()
    preview = client.get("/api/evals/strat/preview?pr=42")
    assert preview.json == sample
    pr["head"]["sha"] = "c" * 40
    assert client.post("/api/evals/strat", json=sample).status_code == 409
    k8s.submit_strat_comparison.assert_not_called()
    pr["head"]["sha"] = sample["candidate"]
    submitted = client.post("/api/evals/strat", json=sample)
    assert submitted.status_code == 202
    identifier = submitted.json["id"]
    assert k8s.submit_strat_comparison.call_args.args[:2] == (identifier, sample)
    assert identifier in client.get("/evals").get_data(as_text=True)
    assert client.get(f"/evals/strat/{identifier}").status_code == 200
    assert client.get(f"/evals/strat/{identifier}?download=1").json["stage"] == "queued"


def test_manifest_does_not_inherit_legacy_credentials():
    from src.dashboard.k8s_orchestrator import PipelineOrchestrator

    orchestrator = PipelineOrchestrator.__new__(PipelineOrchestrator)
    orchestrator.batch_v1 = Mock()
    orchestrator.namespace = "fake"
    orchestrator.submit_strat_comparison("strat-" + "a" * 16, spec(), "adapter", "strat-relay")
    job = orchestrator.batch_v1.create_namespaced_job.call_args.kwargs["body"]
    pod = job.spec.template.spec
    assert pod.automount_service_account_token is False
    env = {entry.name: entry for entry in pod.containers[0].env}
    assert set(env) == {"BREADBOARD_STRAT_REQUEST", "BREADBOARD_STRAT_SANDBOX_IMAGE",
                        "BREADBOARD_EVAL_RUN_ID", "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY"}
    assert env["BREADBOARD_EVAL_RUN_ID"].value == "strat-" + "a" * 16
    assert env["ANTHROPIC_API_KEY"].value_from.secret_key_ref.name == "strat-relay"


def test_strat_adapter_uses_scores_only_and_preserves_unmeasured_results():
    from src.dashboard.strat_adapter import normalize

    request = {**spec(), "arm": "base", "target": spec()["base"]}
    summary = {"per_case": {"fixture-1": {
        "feasibility_score": {"value": 1, "stability": {"mean": 1.5, "error_count": 0},
                              "rationale": "private prose"},
        "scope_score": {"value": 2, "stability": {"error_count": 1}},
        "architecture_score": {"value": None, "error": "private error"},
        "files_exist": {"value": False},
    }}}
    assert normalize(request, summary, {"provenance": request, "cost_usd": 0.2}) == {
        "provenance": request, "cost_usd": 0.2,
        "cases": {"fixture-1": {"scores": {"feasibility_score": 1.5},
                                "gates": {"files_exist": False}}},
    }
    with pytest.raises(ValueError, match="provenance"):
        normalize(request, summary, {"provenance": {}})


def test_strat_adapter_refuses_to_run_without_isolated_backend(tmp_path, monkeypatch):
    from src.dashboard import strat_adapter

    monkeypatch.setattr(strat_adapter, "BACKEND", tmp_path / "missing")
    request = tmp_path / "request.json"
    request.write_text(json.dumps({**spec(), "arm": "base", "target": spec()["base"]}))
    with pytest.raises(ValueError, match="sandbox backend is not installed"):
        strat_adapter.run(request, tmp_path / "result.json")
    assert not (tmp_path / "result.json").exists()


def test_strat_adapter_ingests_harness_output_from_fixture_backend(tmp_path, monkeypatch):
    from src.dashboard import strat_adapter

    backend = tmp_path / "fixture-backend"
    # JSON is also valid YAML. No network or model client in the fixture.
    backend.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\nfrom pathlib import Path\n"
        "request = json.loads(Path(sys.argv[1]).read_text())\n"
        "out = Path(sys.argv[2])\n"
        "(out / 'summary.yaml').write_text(json.dumps({'per_case': {"
        "'fixture-1': {'files_exist': {'value': True}}}}))\n"
        "(out / 'receipt.json').write_text(json.dumps({'provenance': request}))\n"
    )
    backend.chmod(0o755)
    monkeypatch.setattr(strat_adapter, "BACKEND", backend)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "unused-test-value")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", strat_adapter.RELAY_URL)
    request = tmp_path / "request.json"
    request.write_text(json.dumps({**spec(), "arm": "candidate", "target": spec()["candidate"]}))
    result_path = tmp_path / "result.json"
    strat_adapter.run(request, result_path)
    assert json.loads(result_path.read_text())["cases"]["fixture-1"]["gates"] == {"files_exist": True}



def test_strat_adapter_only_passes_model_relay_credentials():
    from src.dashboard.strat_adapter import RELAY_URL, relay_environment

    env = {"ANTHROPIC_BASE_URL": RELAY_URL, "ANTHROPIC_API_KEY": "relay-fixture",
           "CLAUDE_CODE_USE_VERTEX": "1", "GOOGLE_APPLICATION_CREDENTIALS": "/ignored",
           "CLOUD_ML_REGION": "global", "ANTHROPIC_VERTEX_PROJECT_ID": "ignored",
           "ANTHROPIC_AUTH_TOKEN": "ignored", "PYTHONPATH": "/caller-controlled"}
    assert relay_environment(env) == {
        "ANTHROPIC_BASE_URL": RELAY_URL, "ANTHROPIC_API_KEY": "relay-fixture",
        "PYTHONPATH": "/app:/opt/openshell/python",
    }
    with pytest.raises(ValueError, match="Relay credentials"):
        relay_environment({**env, "ANTHROPIC_BASE_URL": "https://api.anthropic.com"})


@pytest.mark.parametrize(("query", "panel", "script"), [
    ("", "Compare a Strat Creator PR", None),
    ("?mode=pr", "Compare a Strat Creator PR", None),
    ("?mode=drafts", "Compare two skill drafts", "/static/js/strat_drafts.js"),
    ("?mode=legacy", "Submit Eval Run", "/static/js/evals.js"),
    ("?mode=unknown", "Compare a Strat Creator PR", None),
])
def test_evals_show_only_selected_mode(monkeypatch, query, panel, script):
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    response = webapp.create_app().test_client().get("/evals" + query)
    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert html.count('aria-current="page"') == 1
    for heading in ("Compare a Strat Creator PR", "Compare two skill drafts", "Submit Eval Run"):
        assert (heading in html) == (heading == panel)
    for path in ("/static/js/strat_drafts.js", "/static/js/evals.js"):
        assert (path in html) == (path == script)


def test_strat_sandbox_stages_one_case_and_runs_harness_in_order(tmp_path):
    from src.dashboard import strat_sandbox as sb

    for name in ("project", "harness"):
        (tmp_path / name).mkdir()
    client = Mock()
    request = {**spec(), "arm": "base"}
    transcript = []

    def execute(name, command, **kwargs):
        assert kwargs["workspace"] == sb.WORKSPACE
        if command[0] == "/bin/sh" and command[1] == "-c" and command[2].startswith("cd "):
            stage = next(argument.rsplit("/", 1)[-1] for argument in command if argument.endswith(".py"))
            transcript.append(stage)
            assert kwargs["env"] == ({"ANTHROPIC_API_KEY": "fixture"}
                                     if stage in {"execute.py", "score.py"} else None)
            if stage == "workspace.py":
                assert command[-1] == "fixture-1"
                return Mock(exit_code=0, stdout=json.dumps({
                    "workspace": "/tmp/agent-eval/fixture",
                    "cases": [{"case_id": "fixture-1"}],
                }))
            if stage == "execute.py":
                assert command[command.index("--subagent-model") + 1] == "subagent-model"
        return Mock(exit_code=0, stdout="per_case: {}")

    client.exec.side_effect = execute
    assert sb.run_harness(client, "fixture", request, tmp_path,
                          {"ANTHROPIC_API_KEY": "fixture"}) == "per_case: {}"
    assert transcript == ["workspace.py", "execute.py", "collect.py", "score.py"]


def test_strat_sandbox_confirms_deletion_after_rpc_timeout():
    import grpc
    from src.dashboard import strat_sandbox as sb

    class Deadline(grpc.RpcError):
        def code(self):
            return grpc.StatusCode.DEADLINE_EXCEEDED

    client = Mock()
    client.delete.side_effect = Deadline()
    sb.delete_sandbox(client, "fixture")
    client.wait_deleted.assert_called_once_with("fixture", workspace=sb.WORKSPACE, timeout_seconds=60)


def test_draft_launch_passes_text_to_job_without_persisting_it(tmp_path, monkeypatch):
    profile = {k: v for k, v in spec().items() if k not in {"base", "candidate", "pr"}}
    monkeypatch.setenv("BREADBOARD_STRAT_PROFILE", json.dumps(profile))
    monkeypatch.setenv("BREADBOARD_STRAT_ADAPTER_IMAGE", "example.org/adapter@sha256:" + "a" * 64)
    monkeypatch.setenv("BREADBOARD_STRAT_RELAY_SECRET", "strat-relay")
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    k8s = Mock()
    monkeypatch.setattr(webapp, "get_orchestrator", lambda: k8s)
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    client = app.test_client()
    drafts = {"base": "private draft A", "candidate": "private draft B"}
    assert b"Run both drafts" in client.get("/evals?mode=repo-drafts").data
    response = client.post("/api/evals/strat/drafts", json={"profile": {}, "drafts": drafts})
    assert response.status_code == 409
    k8s.submit_strat_comparison.assert_not_called()
    response = client.post("/api/evals/strat/drafts", json={"profile": profile, "drafts": drafts})
    assert response.status_code == 202
    call = k8s.submit_strat_comparison.call_args
    request = call.args[1]
    assert request["base"] == request["candidate"] == profile["definition"]
    assert call.kwargs["drafts"] == drafts
    report = client.get(f"/evals/strat/{response.json['id']}?download=1")
    assert report.json["spec"]["draft_sha256"] == {
        key: sc.draft_digest(value.encode()) for key, value in drafts.items()
    }
    assert "private draft" not in report.get_data(as_text=True)


def test_worker_forwards_only_each_arms_draft_on_stdin(tmp_path):
    values = {"base": "draft A", "candidate": "draft B"}
    request = {**spec(), "mode": "drafts",
               "draft_sha256": {key: sc.draft_digest(value.encode()) for key, value in values.items()}}
    request["base"] = request["candidate"] = request["definition"]
    adapter = tmp_path / "fixture"
    adapter.write_text(
        "#!/usr/bin/env python3\nimport hashlib, json, sys\nfrom pathlib import Path\n"
        "req = json.loads(Path(sys.argv[1]).read_text())\n"
        "assert hashlib.sha256(sys.stdin.buffer.read()).hexdigest() == req['draft_sha256'][req['arm']]\n"
        f"result = {result()!r}\n"
        "result['provenance'] = req\n"
        "Path(sys.argv[2]).write_text(json.dumps(result))\n"
    )
    adapter.chmod(0o755)
    assert sc.execute(request, tmp_path / "output", str(adapter), values) == 0
    assert "draft A" not in (tmp_path / "output/comparison.json").read_text()
    with pytest.raises(ValueError, match="hashes"):
        sc.execute(request, tmp_path / "other", str(adapter), {**values, "base": "changed"})


@pytest.mark.parametrize("drafts", [
    {"base": "same", "candidate": "same"},
    {"base": " ", "candidate": "other"},
    {"base": "é" * 32_001, "candidate": "other"},
])
def test_rejects_invalid_draft_pairs(drafts):
    with pytest.raises(ValueError):
        sc.draft_payload(drafts)


def epic_spec():
    from src.dashboard.eval_profiles import get_profile

    value = spec()
    for key in ("context", "rubric"):
        del value[key]
    return {**value, "profile": "epic", "config": get_profile("epic").config}


def test_epic_uses_own_scores_gates_and_conditional_checks():
    from src.dashboard.eval_profiles import get_profile
    from src.dashboard.strat_adapter import normalize

    profile = get_profile("epic")
    request = epic_spec()
    assert sc.validate_spec(request) == request
    gates = {
        key: ({"skipped": True} if key in profile.optional else {"value": True})
        for key in profile.gates
    }
    def arm(score):
        per_case = {**gates, "sme_input_fidelity": {"skipped": True},
                    "decomposition_quality": {"value": score}}
        return normalize(request, {"per_case": {"fixture-1": per_case}}, {"provenance": request})

    baseline, candidate = arm(3), arm(5)
    report = sc.compare(request["cases"], baseline, candidate, profile)
    assert report["verdict"] == "improved"
    assert report["cases"][0]["deltas"] == {"decomposition_quality": 2}
    candidate["cases"]["fixture-1"]["skipped"].remove("triage_expectation")
    assert sc.compare(request["cases"], baseline, candidate, profile)["verdict"] == "incomplete"


def test_epic_launch_uses_its_own_repo_and_routing(tmp_path, monkeypatch):
    import urllib.request
    from io import BytesIO

    data = epic_spec()
    profile = {key: value for key, value in data.items() if key not in {"pr", "base", "candidate"}}
    monkeypatch.setenv("BREADBOARD_EPIC_PROFILE", json.dumps(profile))
    monkeypatch.setenv("BREADBOARD_EPIC_ADAPTER_IMAGE", "example.org/adapter@sha256:" + "a" * 64)
    monkeypatch.setenv("BREADBOARD_EPIC_RELAY_SECRET", "epic-relay")
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    k8s = Mock()
    monkeypatch.setattr(webapp, "get_orchestrator", lambda: k8s)

    def fake_urlopen(url, **kwargs):
        assert url == "https://api.github.com/repos/fullsend-ai/epic-creator/pulls/42"
        return BytesIO(json.dumps({
            "base": {"sha": data["base"]}, "head": {"sha": data["candidate"]},
        }).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    client = app.test_client()
    assert b"Compare an Epic" not in client.get("/evals").data
    assert b"Compare an Epic Creator PR" in client.get("/evals?profile=epic").data
    assert b"skills/epic-decompose/SKILL.md" in client.get("/evals?profile=epic&mode=repo-drafts").data
    preview = client.get("/api/evals/strat/preview?profile=epic&pr=42")
    assert preview.json == data
    submitted = client.post("/api/evals/strat?profile=epic", json=data)
    assert submitted.status_code == 202
    assert k8s.submit_strat_comparison.call_args.args[3] == "epic-relay"
    report = client.get(f"/evals/strat/{submitted.json['id']}")
    assert b"Epic Creator PR #42" in report.data


def test_pr_and_drafts_show_run_plan_without_legacy_controls(monkeypatch):
    profile = {key: value for key, value in epic_spec().items()
               if key not in {"pr", "base", "candidate"}}
    monkeypatch.setenv("BREADBOARD_EPIC_PROFILE", json.dumps(profile))
    monkeypatch.setenv("BREADBOARD_EPIC_ADAPTER_IMAGE", "example.org/adapter@sha256:" + "a" * 64)
    monkeypatch.setenv("BREADBOARD_EPIC_RELAY_SECRET", "epic-relay")
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    client = webapp.create_app().test_client()
    for mode in ("pr", "repo-drafts"):
        html = client.get(f"/evals?profile=epic&mode={mode}").get_data(as_text=True)
        assert "What stays fixed" in html
        assert "Decomposition quality (1–5)" in html
        assert "1 per version" in html
        assert "fixed-judge" in html
        assert "Submit Eval Run" not in html
        assert ("strat-diff-link" in html) == (mode == "pr")
        assert ("Inspect changed lines" in html) == (mode == "repo-drafts")


def test_profile_dropdown_selects_current_skill_and_preserves_mode():
    client = webapp.create_app().test_client()
    html = client.get("/evals?profile=epic&mode=repo-drafts").get_data(as_text=True)
    assert '<label for="eval-profile"' in html
    assert '<select id="eval-profile" name="profile"' in html
    assert '<option value="epic" selected>Epic Creator</option>' in html
    assert '<option value="strat">Strat Creator</option>' in html
    assert 'name="mode" value="repo-drafts"' in html
    assert 'id="eval-profile"' not in client.get("/evals?mode=legacy").get_data(as_text=True)


def test_case_selection_is_pinned_ordered_and_shared(monkeypatch):
    import urllib.request
    from io import BytesIO

    sample = spec()
    profile = {key: value for key, value in sample.items() if key not in {"pr", "base", "candidate"}}
    profile["case_catalog"] = ["fixture-1", "fixture-2", "fixture-3"]
    monkeypatch.setenv("BREADBOARD_STRAT_PROFILE", json.dumps(profile))
    monkeypatch.setenv("BREADBOARD_STRAT_ADAPTER_IMAGE", "example.org/adapter@sha256:" + "a" * 64)
    monkeypatch.setenv("BREADBOARD_STRAT_RELAY_SECRET", "strat-relay")
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    k8s = Mock()
    monkeypatch.setattr(webapp, "get_orchestrator", lambda: k8s)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *args, **kwargs: BytesIO(json.dumps({
        "base": {"sha": sample["base"]}, "head": {"sha": sample["candidate"]},
    }).encode()))

    client = webapp.create_app().test_client()
    assert client.get("/api/evals/strat/preview?pr=42&case=unknown").status_code == 400
    assert client.get("/api/evals/strat/preview?pr=42&case=fixture-1&case=fixture-1").status_code == 400
    data = client.get("/api/evals/strat/preview?pr=42&case=fixture-3&case=fixture-1").json
    assert data["cases"] == ["fixture-1", "fixture-3"]
    assert data["catalog_size"] == 3
    assert "case_catalog" not in data
    assert sc.select_cases(profile)["cases"] == profile["cases"]
    html = client.get("/evals?mode=repo-drafts&case=fixture-3").get_data(as_text=True)
    assert 'value="fixture-3" checked' in html and "Select all 3" in html


def test_stage_deadlines_cover_larger_serial_case_selections():
    first = spec()
    whole = {**first, "cases": ["fixture-1", "fixture-2", "fixture-3"]}
    assert sc.stage_timeouts(whole)["execute"] > sc.stage_timeouts(first)["execute"]
    assert sc.job_deadline(whole) > sc.job_deadline(first)


@pytest.mark.parametrize(("cases", "verdict", "expected"), [
    (["fixture-1"], "improved", "Smoke test completed. No overall quality verdict."),
    (["fixture-1", "fixture-2"], "improved", "Improved on the tested cases"),
    (["fixture-1"], "incomplete", "Incomplete"),
])
def test_result_headline_matches_evidence(tmp_path, cases, verdict, expected):
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    run_id = "strat-" + "a" * 16
    folder = tmp_path / run_id
    folder.mkdir()
    sc.publish(folder / "comparison.json", {
        "stage": "finished", "verdict": verdict, "spec": {**spec(), "cases": cases, "catalog_size": 3},
    })
    html = app.test_client().get(f"/evals/strat/{run_id}").get_data(as_text=True)
    assert expected in html
    assert "Compare again with these cases" in html
    assert "case=fixture-1" in html


@pytest.mark.parametrize("key", ["strat", "epic"])
def test_custom_case_formats_scenario_but_does_not_feed_criteria_to_skill(tmp_path, key):
    import yaml
    from src.dashboard.eval_custom_case import write_custom_case

    if key == "epic":
        (tmp_path / ".context").mkdir()
        (tmp_path / ".context/rhai-components.txt").write_text("Dashboard\nKServe\n")
    sample = {"task": "Keep every P0 requirement.\n\nUse Markdown.", "criteria": "Secret quality target"}
    write_custom_case(tmp_path, key, sample)
    data = yaml.safe_load((tmp_path / "input.yaml").read_text())
    assert sample["task"] in data.values()
    assert sample["criteria"] not in (tmp_path / "input.yaml").read_text()
    assert yaml.safe_load((tmp_path / "annotations.yaml").read_text())["custom_criteria"] == sample["criteria"]
    artifacts = list(tmp_path.rglob("*.md"))
    assert any(sample["task"] in artifact.read_text() for artifact in artifacts)
    assert all(sample["criteria"] not in artifact.read_text() for artifact in artifacts)


def test_custom_case_queues_both_arms_without_text_in_report(tmp_path, monkeypatch):
    profile = {k: v for k, v in spec().items() if k not in {"base", "candidate", "pr"}}
    monkeypatch.setenv("BREADBOARD_STRAT_PROFILE", json.dumps(profile))
    monkeypatch.setenv("BREADBOARD_STRAT_ADAPTER_IMAGE", "example.org/adapter@sha256:" + "a" * 64)
    monkeypatch.setenv("BREADBOARD_STRAT_RELAY_SECRET", "strat-relay")
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    k8s = Mock()
    monkeypatch.setattr(webapp, "get_orchestrator", lambda: k8s)
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    client = app.test_client()
    scenario = {"task": "test task", "criteria": "test criterion"}
    launch = {"profile": profile, "drafts": {"base": "A", "candidate": "B"}, "custom_case": scenario}
    assert client.post("/api/evals/strat/drafts", json={**launch, "cases": ["fixture-1"]}).status_code == 400
    k8s.submit_strat_comparison.assert_not_called()
    response = client.post("/api/evals/strat/drafts", json=launch)
    assert response.status_code == 202
    request = k8s.submit_strat_comparison.call_args.args[1]
    assert request["cases"] == [sc.CUSTOM_CASE_ID]
    assert request["custom_case"] == sc.custom_case_info(scenario)
    assert k8s.submit_strat_comparison.call_args.kwargs["custom"] == scenario
    report = client.get(f"/evals/strat/{response.json['id']}?download=1").get_data(as_text=True)
    assert "test task" not in report and "test criterion" not in report


def test_custom_case_criteria_normalized_and_compared():
    from src.dashboard.strat_adapter import normalize

    request = {**spec(), "mode": "drafts", "candidate": spec()["base"],
               "cases": [sc.CUSTOM_CASE_ID],
               "draft_sha256": {"base": "a"*64, "candidate": "b"*64},
               "custom_case": sc.custom_case_info({"task": "scenario", "criteria": "goal"})}
    def arm(score):
        raw = {**{k: {"value": 1} for k in sc.DIMENSIONS},
               **{k: {"value": True} for k in sc.GATES},
               sc.CUSTOM_CRITERIA_SCORE: {"value": score}}
        return normalize(request, {"per_case": {sc.CUSTOM_CASE_ID: raw}}, {"provenance": request})

    report = sc.compare(request["cases"], arm(0), arm(2), spec=request)
    assert report["verdict"] == "improved"
    assert report["cases"][0]["deltas"]["custom_criteria"] == 2


def test_custom_scenario_shared_with_both_adapter_arms(tmp_path):
    values = {"base": "draft A", "candidate": "draft B"}
    custom = {"task": "preserve the task", "criteria": "preserve the criteria"}
    request = {**spec(), "mode": "drafts", "cases": [sc.CUSTOM_CASE_ID],
               "draft_sha256": {key: sc.draft_digest(value.encode()) for key, value in values.items()},
               "custom_case": sc.custom_case_info(custom)}
    request["base"] = request["candidate"] = request["definition"]
    measurements = result()["cases"]["fixture-1"]
    measurements["scores"]["custom_criteria"] = 1
    adapter = tmp_path / "fixture"
    adapter.write_text(
        "#!/usr/bin/env python3\nimport hashlib, json, sys\nfrom pathlib import Path\n"
        "req = json.loads(Path(sys.argv[1]).read_text())\n"
        "payload = json.load(sys.stdin)\n"
        "assert hashlib.sha256(payload['draft'].encode()).hexdigest() == req['draft_sha256'][req['arm']]\n"
        "case = json.dumps(payload['custom'], sort_keys=True, ensure_ascii=False).encode()\n"
        "assert hashlib.sha256(case).hexdigest() == req['custom_case']['sha256']\n"
        f"result = {{'cases': {{'custom-case': {measurements!r}}}, 'provenance': req}}\n"
        "Path(sys.argv[2]).write_text(json.dumps(result))\n"
    )
    adapter.chmod(0o755)
    output = tmp_path / "output"
    assert sc.execute(request, output, str(adapter), values, custom) == 0
    report = (output / "comparison.json").read_text()
    assert "no observed change" in report
    assert all(text not in report for text in custom.values())


def test_standalone_drafts_has_no_profile_picker_and_queues_no_checkout(tmp_path, monkeypatch):
    monkeypatch.setenv("BREADBOARD_STANDALONE_PROFILE", json.dumps(
        {"skill_model": "sonnet-fixture", "judge_model": "opus-fixture"}))
    monkeypatch.setenv("BREADBOARD_STANDALONE_ADAPTER_IMAGE", "example.org/adapter@sha256:" + "a" * 64)
    monkeypatch.setenv("BREADBOARD_STANDALONE_RELAY_SECRET", "draft-relay")
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    k8s = Mock()
    monkeypatch.setattr(webapp, "get_orchestrator", lambda: k8s)
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    client = app.test_client()
    page = client.get("/evals?mode=drafts&profile=epic").get_data(as_text=True)
    assert 'id="eval-profile"' not in page
    assert 'data-profile="standalone"' in page
    assert "Strategy to decompose" not in page
    assert "Run both drafts" in page
    profile = {"profile": "standalone", "config": "standalone-text-v1",
               "cases": ["custom-case"], "skill_model": "sonnet-fixture", "judge_model": "opus-fixture"}
    payload = {"profile": profile, "drafts": {"base": "A", "candidate": "B"},
               "custom_case": {"task": "scenario", "criteria": "expectation"}}
    response = client.post("/api/evals/strat/drafts?profile=standalone", json=payload)
    assert response.status_code == 202
    request = k8s.submit_strat_comparison.call_args.args[1]
    assert set(request).isdisjoint({"base", "candidate", "definition", "dataset"})
    public = client.get(f"/evals/strat/{response.json['id']}?download=1").json
    assert public["spec"]["custom_case"]["has_criteria"]
    assert "scenario" not in json.dumps(public)


def test_standalone_execution_gets_task_but_not_optional_judge_criteria():
    from src.dashboard.eval_standalone import run

    custom = {"task": "explain webhooks", "criteria": "mention retry behavior"}
    draft = "Write plainly."
    request = {"profile": "standalone", "arm": "base", "draft_sha256": {"base": sc.draft_digest(draft.encode())},
               "custom_case": sc.custom_case_info(custom), "skill_model": "one", "judge_model": "two"}
    client = Mock()
    client.messages.create.side_effect = [
        Mock(content=[Mock(type="text", text="A response.")], stop_reason="end_turn"),
        Mock(content=[Mock(type="text", text='{"task_completion":2,"custom_criteria":1}')]),
    ]
    summary = run(client, request, draft, custom)
    execution, judge = [x.kwargs for x in client.messages.create.call_args_list]
    assert execution["system"] == draft and "tools" not in execution
    assert execution["messages"][0]["content"] == custom["task"]
    assert custom["criteria"] not in json.dumps(execution)
    assert custom["criteria"] in judge["messages"][0]["content"]
    assert summary["per_case"]["custom-case"]["custom_criteria"]["value"] == 1
    assert "A response" not in json.dumps(summary)


def test_runs_list_and_exact_pr_rerun(tmp_path, monkeypatch):
    request = spec()
    profile = {key: value for key, value in request.items() if key not in {"pr", "base", "candidate"}}
    monkeypatch.setenv("BREADBOARD_STRAT_PROFILE", json.dumps(profile))
    monkeypatch.setenv("BREADBOARD_STRAT_ADAPTER_IMAGE", "example.org/adapter@sha256:" + "a" * 64)
    monkeypatch.setenv("BREADBOARD_STRAT_RELAY_SECRET", "strat-relay")
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    k8s = Mock()
    monkeypatch.setattr(webapp, "get_orchestrator", lambda: k8s)
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    client = app.test_client()
    run_id = "strat-" + "a" * 16
    (tmp_path / run_id).mkdir()
    sc.publish(tmp_path / run_id / "comparison.json", {
        "stage": "finished", "verdict": "incomplete", "spec": request,
    })
    assert b"Strat Creator PR #42" in client.get("/evals?mode=runs").data
    assert b"Run again" in client.get(f"/evals/strat/{run_id}").data
    url = f"/api/evals/comparisons/{run_id}/rerun"
    assert client.post(url, json={}).status_code == 400
    k8s.submit_strat_comparison.assert_not_called()
    response = client.post(url, json={"confirmed": True})
    assert response.status_code == 202 and response.json["id"] != run_id
    assert k8s.submit_strat_comparison.call_args.args[1] == request


def test_draft_rerun_inputs_expire_and_are_never_returned(tmp_path, monkeypatch):
    from kubernetes.client.rest import ApiException

    monkeypatch.setenv("BREADBOARD_STANDALONE_PROFILE", json.dumps(
        {"skill_model": "sonnet-fixture", "judge_model": "opus-fixture"}))
    monkeypatch.setenv("BREADBOARD_STANDALONE_ADAPTER_IMAGE", "example.org/adapter@sha256:" + "a" * 64)
    monkeypatch.setenv("BREADBOARD_STANDALONE_RELAY_SECRET", "draft-relay")
    monkeypatch.setattr(webapp, "K8S_AVAILABLE", True)
    k8s = Mock()
    monkeypatch.setattr(webapp, "get_orchestrator", lambda: k8s)
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    client = app.test_client()
    run_id = "strat-" + "b" * 16
    (tmp_path / run_id).mkdir()
    inputs = {"base": "private draft A", "candidate": "private draft B"}
    custom = {"task": "private task", "criteria": "private criteria"}
    request = {"profile": "standalone", "mode": "drafts", "config": "standalone-text-v1",
               "cases": ["custom-case"], "skill_model": "sonnet-fixture", "judge_model": "opus-fixture",
               "draft_sha256": {arm: sc.draft_digest(text.encode()) for arm, text in inputs.items()},
               "custom_case": sc.custom_case_info(custom)}
    sc.publish(tmp_path / run_id / "comparison.json", {
        "stage": "finished", "verdict": "incomplete", "spec": request,
    })
    assert b"Skill drafts" in client.get("/evals?mode=runs").data
    url = f"/api/evals/comparisons/{run_id}/rerun"
    k8s.strat_rerun_inputs.side_effect = ApiException(status=404)
    assert client.post(url, json={"confirmed": True}).status_code == 410
    k8s.submit_strat_comparison.assert_not_called()
    k8s.strat_rerun_inputs.side_effect = None
    k8s.strat_rerun_inputs.return_value = (inputs, custom)
    response = client.post(url, json={"confirmed": True})
    assert response.status_code == 202
    assert k8s.submit_strat_comparison.call_args.kwargs == {"drafts": inputs, "custom": custom}
    assert b"private" not in response.data
    assert "private" not in (tmp_path / response.json["id"] / "comparison.json").read_text()


def test_comparison_progress_is_allowlisted_and_reports_terminal_state(tmp_path, monkeypatch):
    from src.dashboard.eval_progress import emit

    monkeypatch.setattr(webapp, "K8S_AVAILABLE", False)
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    client = app.test_client()
    run_id = "strat-" + "c" * 16
    root = tmp_path / run_id
    root.mkdir()
    sc.publish(root / "comparison.json", {"stage": "running base", "spec": spec()})
    url = f"/api/evals/comparisons/{run_id}/progress"
    assert client.get(url).json["events"] == [{"at": None, "message": "A · Baseline is running"}]
    events = root / "progress.jsonl"
    emit("sandbox_ready", "base", events)
    with events.open("a") as stream:
        stream.write('{"event":"arbitrary private output","arm":"base","at":"2026-12-07T15:00:00+00:00"}\n')
    report = client.get(url)
    assert report.headers["Cache-Control"] == "no-store"
    assert not report.json["terminal"]
    assert [row["message"] for row in report.json["events"]] == ["A · Baseline · OpenShell sandbox ready"]
    sc.publish(root / "comparison.json", {"stage": "finished", "verdict": "incomplete", "spec": spec()})
    assert client.get(url).json["terminal"]
    assert b"Job progress" in client.get(f"/evals/strat/{run_id}").data


def test_relay_projection_groups_exact_arm_and_role_without_request_contents():
    from urllib.parse import parse_qs, urlsplit
    from src.dashboard.eval_relay import read_telemetry

    run_id = "strat-" + "d" * 16

    def fetch(path):
        url = urlsplit(path)
        assert url.path == "/api/private/v1/projects/draft-evals/telemetry/requests"
        label = parse_qs(url.query)["run_id"][0]
        assert label.startswith(run_id + ".")
        row = {"run_id": label, "project_id": "draft-evals", "operation": "generation",
               "usage_status": "complete", "resolved_model": "sonnet",
               "usage": {"input_tokens": 10, "output_tokens": 5},
               "context": "private prompt must not appear"}
        return {"items": [row, {**row, "usage_status": "unavailable", "http_status": 500},
                          {**row, "operation": "count_tokens"},
                          {**row, "project_id": "wrong"}, {**row, "run_id": "other"}]}

    result = read_telemetry(fetch, run_id, "standalone")
    assert result["correlated"]
    role = result["arms"]["candidate"]["judging"]
    assert (role["requests"], role["measured"], role["failed"]) == (2, 1, 1)
    assert role["tokens"]["input_tokens"] == 10 and role["partial"]
    assert "private prompt" not in json.dumps(result)


def test_standalone_relay_headers_identify_arm_and_phase():
    from src.dashboard.eval_standalone import run

    custom = {"task": "Explain logs", "criteria": ""}
    draft = "Write plainly."
    run_id = "strat-" + "e" * 16
    req = {"profile": "standalone", "arm": "candidate", "relay_run_id": run_id,
           "draft_sha256": {"candidate": sc.draft_digest(draft.encode())},
           "custom_case": sc.custom_case_info(custom), "skill_model": "one", "judge_model": "two"}
    client = Mock()
    client.messages.create.side_effect = [
        Mock(content=[Mock(type="text", text="A response.")], stop_reason="end_turn"),
        Mock(content=[Mock(type="text", text='{"task_completion":2}')]),
    ]
    run(client, req, draft, custom)
    samples = [call.kwargs["extra_headers"]["x-shim-run-id"] for call in client.messages.create.call_args_list]
    assert samples == [f"{run_id}.candidate.execution", f"{run_id}.candidate.judging"]


def test_untagged_report_does_not_guess_relay_usage(tmp_path, monkeypatch):
    orch = Mock()
    monkeypatch.setattr(webapp, "get_orchestrator", lambda: orch)
    app = webapp.create_app()
    app.config.update(TESTING=True, STRAT_ARTIFACT_ROOT=tmp_path)
    run_id = "strat-" + "f" * 16
    folder = tmp_path / run_id
    folder.mkdir()
    sc.publish(folder / "comparison.json", {"stage": "finished", "spec": spec()})
    assert app.test_client().get(f"/api/evals/comparisons/{run_id}/relay").json == {"status": "untagged"}
    orch.eval_relay_reader.assert_not_called()


def test_relay_run_id_survives_fixed_comparison_mount(tmp_path):
    run_id = "strat-" + "b" * 16
    output = tmp_path / "comparison"
    adapter = tmp_path / "adapter"
    adapter.write_text(
        "#!/usr/bin/env python3\nimport json, sys\nfrom pathlib import Path\n"
        "request = json.loads(Path(sys.argv[1]).read_text())\n"
        f"assert request['relay_run_id'] == {run_id!r}\n"
        f"result = {result()!r}\n"
        "result['provenance'] = request\n"
        "Path(sys.argv[2]).write_text(json.dumps(result))\n"
    )
    adapter.chmod(0o755)
    assert sc.execute(spec(), output, str(adapter), run_id=run_id) == 0
    assert json.loads((output / "comparison.json").read_text())["relay_tagged"]
    assert json.loads((output / "candidate/request.json").read_text())["relay_run_id"] == run_id
