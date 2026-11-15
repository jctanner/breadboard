import json
import os
import subprocess

import pytest

from src.dashboard.job_overrides import (
    DEFAULT_IMAGE,
    job_image,
    relay_override,
    validate_job_overrides,
)
from src.dashboard.job_scripts import normalize_script_spec, script_phase

KEY = "rk-0123456789abcdef0123456789abcdef"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _orchestrator():
    from src.dashboard.k8s_orchestrator import PipelineOrchestrator

    orch = object.__new__(PipelineOrchestrator)
    orch.namespace = "ai-pipeline"
    orch.model_relay_url = "http://model-relay.ai-pipeline.svc.cluster.local:8080/v1"
    orch.model_relay_project = "vertex-shim-local"
    orch.gcp_credentials_secret = "gcp-credentials-relay"
    return orch


def _script_job(args):
    spec = normalize_script_spec({"path": "var/benchmarks/strat-workflow/scripts/selfcheck.sh"})
    return _orchestrator()._create_job_manifest(script_phase(spec), "", "claude-haiku-5-5", "cli",
                                                {"script": spec, **args})


# --- image ---------------------------------------------------------------


def test_default_image_unchanged():
    assert job_image({}) == DEFAULT_IMAGE
    job = _script_job({})
    assert job.spec.template.spec.containers[0].image == "pipeline-agent:latest"
    assert job.metadata.annotations["image"] == "pipeline-agent:latest"


def test_image_override_on_phase_and_eval_jobs():
    job = _script_job({"image": "pipeline-agent:rhaistrat-initiative-tests-2.1.296"})
    assert job.spec.template.spec.containers[0].image == "pipeline-agent:rhaistrat-initiative-tests-2.1.296"
    assert job.spec.template.spec.containers[0].image_pull_policy == "Never"
    assert job.metadata.annotations["image"] == "pipeline-agent:rhaistrat-initiative-tests-2.1.296"

    eval_job = _orchestrator()._create_eval_job_manifest(
        "github.com/o/r@main:cfg", "claude-haiku-5-5", "https://github.com/o/ctx", "main", "files", "",
        "https://github.com/o/harness", {"image": "pipeline-agent:other"})
    assert eval_job.spec.template.spec.containers[0].image == "pipeline-agent:other"
    assert eval_job.metadata.annotations["image"] == "pipeline-agent:other"


@pytest.mark.parametrize("image", [
    "quay.io/evil/pipeline-agent:latest", "pipeline-agent", "pipeline-agent:", "pipeline-agent:a b",
    "pipeline-agent:../x", "other:latest", 5,
])
def test_image_must_be_local_pipeline_agent(image):
    with pytest.raises(ValueError):
        job_image({"image": image})


# --- relay project ---------------------------------------------------------


def test_relay_override_sets_project_and_key_env_not_annotations():
    job = _script_job({"relay_project": "rhaistrat-initiative-tests", "relay_workload_key": KEY})
    env = {e.name: e.value for e in job.spec.template.spec.containers[0].env}
    assert env["ANTHROPIC_VERTEX_PROJECT_ID"] == "rhaistrat-initiative-tests"
    assert env["GOOGLE_CLOUD_PROJECT"] == "rhaistrat-initiative-tests"
    assert env["PIPELINE_RELAY_PROJECT"] == "rhaistrat-initiative-tests"
    assert env["PIPELINE_RELAY_WORKLOAD_KEY"] == KEY
    assert job.metadata.annotations["relay-project"] == "rhaistrat-initiative-tests"
    assert KEY not in json.dumps(job.metadata.annotations)
    assert KEY not in json.dumps(job.metadata.labels)


def test_no_relay_override_keeps_dashboard_project():
    env = {e.name: e.value for e in _script_job({}).spec.template.spec.containers[0].env}
    assert env["GOOGLE_CLOUD_PROJECT"] == "vertex-shim-local"
    assert env["ANTHROPIC_VERTEX_PROJECT_ID"] == "vertex-shim-local"
    assert "PIPELINE_RELAY_PROJECT" not in env and "PIPELINE_RELAY_WORKLOAD_KEY" not in env


@pytest.mark.parametrize("args", [
    {"relay_project": "p"}, {"relay_workload_key": KEY}, {"relay_project": "a b", "relay_workload_key": KEY},
    {"relay_project": "p", "relay_workload_key": "short"},
])
def test_relay_override_needs_both_valid(args):
    with pytest.raises(ValueError):
        relay_override(args)


def test_validate_overrides_scope():
    relay = {"relay_project": "p", "relay_workload_key": KEY}
    validate_job_overrides(relay, execution="kubernetes", script_job=True, relay_routed=True)
    with pytest.raises(ValueError, match="script jobs"):
        validate_job_overrides(relay, execution="kubernetes", script_job=False, relay_routed=True)
    with pytest.raises(ValueError, match="route jobs"):
        validate_job_overrides(relay, execution="kubernetes", script_job=True, relay_routed=False)
    with pytest.raises(ValueError, match="Kubernetes"):
        validate_job_overrides({"image": "pipeline-agent:x"}, execution="openshell", script_job=True,
                               relay_routed=True)


# --- in-pod setup (scripts/lib/job_setup.sh) ---------------------------------


def test_job_setup_writes_relay_credential(tmp_path):
    script = f"""
set -euo pipefail
source {ROOT}/scripts/lib/job_setup.sh
job_setup_relay_credentials
echo "GAC=$GOOGLE_APPLICATION_CREDENTIALS"
echo "PROJECT=$GOOGLE_CLOUD_PROJECT/$ANTHROPIC_VERTEX_PROJECT_ID"
echo "KEYVAR=${{PIPELINE_RELAY_WORKLOAD_KEY:-unset}}"
"""
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "PIPELINE_RELAY_PROJECT": "rhaistrat-initiative-tests",
           "PIPELINE_RELAY_WORKLOAD_KEY": KEY, "GOOGLE_APPLICATION_CREDENTIALS": "/home/pipelineagent/.config/gcloud/credentials.json"}
    out = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, check=True).stdout
    lines = dict(line.split("=", 1) for line in out.splitlines() if "=" in line)
    cred = tmp_path / ".config/relay-adc/credentials.json"
    assert lines["GAC"] == str(cred)
    assert lines["PROJECT"] == "rhaistrat-initiative-tests/rhaistrat-initiative-tests"
    assert lines["KEYVAR"] == "unset"
    assert KEY not in out
    config = json.loads(cred.read_text())
    assert config["audience"].endswith("/workloadIdentityPools/rhaistrat-initiative-tests/providers/vertex-shim")
    assert config["credential_source"]["file"] == str(tmp_path / ".config/relay-adc/workload-key")
    assert (tmp_path / ".config/relay-adc/workload-key").read_text() == KEY
    assert oct(cred.stat().st_mode & 0o777) == "0o600"
    assert oct((tmp_path / ".config/relay-adc/workload-key").stat().st_mode & 0o777) == "0o600"


def test_job_setup_relay_noop_without_project(tmp_path):
    script = f"source {ROOT}/scripts/lib/job_setup.sh; job_setup_relay_credentials; echo \"GAC=$GOOGLE_APPLICATION_CREDENTIALS\""
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path), "GOOGLE_APPLICATION_CREDENTIALS": "/mounted/credentials.json"}
    out = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True, check=True).stdout
    assert "GAC=/mounted/credentials.json" in out
    assert not (tmp_path / ".config").exists()
