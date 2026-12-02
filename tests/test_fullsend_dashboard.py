from __future__ import annotations

import importlib.util
from pathlib import Path


MODULE_PATH = Path(__file__).parents[1] / "src/fullsend-dashboard/app.py"
SPEC = importlib.util.spec_from_file_location("fullsend_dashboard_app", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class FakeCollector:
    def state(self):
        return {
            "collected_at": "2026-08-21T00:00:00+00:00",
            "sources": {"github": {"errors": []}, "kubernetes": {"errors": []}},
            "github": {"repos": []},
            "agents": [],
            "jobs": [],
            "events": [],
        }


def test_health_and_state_endpoints():
    client = MODULE.create_app(FakeCollector()).test_client()
    assert client.get("/healthz").get_json() == {"status": "ok"}
    assert client.get("/api/state").get_json()["events"] == []
    assert client.get("/").status_code == 200


class FakeForgeCollector(MODULE.FullsendCollector):
    """Answers GitHub API calls from fixtures instead of a forge."""

    REPOS = [
        {"id": 1, "full_name": "fullsend-ai/fullsend"},
        {"id": 2, "full_name": "fullsend-dev/triage-target"},
        {"id": 3, "full_name": "fullsend-dev/onboarded"},
    ]
    RUNS = {
        "fullsend-dev/triage-target": [{"id": 10, "name": "fullsend", "created_at": "2026-12-01T00:00:00Z"}],
        "fullsend-dev/onboarded": [{"id": 20, "name": "fullsend", "created_at": "2026-12-02T00:00:00Z"}],
    }

    def __init__(self):
        super().__init__()
        self.calls = []

    def _github_get(self, path, params=None):
        self.calls.append((path, params))
        if path == "repositories":
            # This forge ignores `since`, as the emulator may: discovery must stop.
            return self.REPOS
        if path.endswith("/actions/runs"):
            return {"workflow_runs": self.RUNS.get(path[len("repos/"):-len("/actions/runs")], [])}
        return {"jobs": []}


def test_repositories_with_runs_are_discovered_newest_first(monkeypatch):
    monkeypatch.delenv("GITHUB_REPOS", raising=False)
    collector = FakeForgeCollector()
    state = collector.github_state()
    assert [repo["name"] for repo in state["repos"]] == ["fullsend-dev/onboarded", "fullsend-dev/triage-target"]
    assert [path for path, _ in collector.calls].count("repositories") == 1
    assert collector.github_repos == ["fullsend-dev/onboarded", "fullsend-dev/triage-target"]


def test_a_pinned_list_is_used_as_given(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOS", "fullsend-ai/fullsend")
    collector = FakeForgeCollector()
    state = collector.github_state()
    assert [repo["name"] for repo in state["repos"]] == ["fullsend-ai/fullsend"]
    assert "repositories" not in [path for path, _ in collector.calls]
