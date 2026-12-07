"""Stage pinned public Strat inputs and run the harness in a Relay-only sandbox."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

import yaml

from src.dashboard.eval_custom_case import EPIC_CONTEXT, add_custom_judge, write_custom_case
from src.dashboard.eval_profiles import get_profile
from src.dashboard.eval_relay import relay_label
from src.dashboard.eval_progress import emit
from src.dashboard.strat_adapter import relay_environment
from src.dashboard.strat_comparison import (
    CUSTOM_CASE_ID, MAX_ARM_INPUT_BYTES, MAX_DRAFT_BYTES, custom_case_info, draft_digest,
    stage_timeouts, validate_spec,
)

STRAT = "fullsend-ai/strat-creator"
SOURCES = {
    "base": STRAT, "candidate": STRAT, "definition": STRAT,
    "dataset": "fullsend-ai/strat-creator-evals",
    "harness": "fullsend-ai/agent-eval-harness",
    "rubric": "fullsend-ai/assess-strat",
    "context": "opendatahub-io/architecture-context",
}
RUNNER_PIN = "0b234f1b90280e18d999035aea94cca64f3e0ba2"
EPIC_RUNNER_PIN = "9ab4656d0aefff46347e32cf7859cc4f8ca36901"
WORKSPACE = "breadboard"
ROOT = "/sandbox/strat"
PYTHON = "/app/.venv/bin/python"


def fetch(repo, sha, destination, *paths):
    """Fetch exact Git trees without checking out or executing repository hooks."""
    with tempfile.TemporaryDirectory(prefix="strat-source-") as path:
        def git(*args, **kwargs):
            return subprocess.run(["git", "-C", path, *args], check=True, timeout=150,
                                  stderr=subprocess.PIPE, **kwargs)

        git("init", "-q", "--bare")
        git("-c", "credential.helper=", "fetch", "--depth=1", "--no-tags",
            f"https://github.com/{repo}.git", sha)
        actual = git("rev-parse", "FETCH_HEAD^{commit}", stdout=subprocess.PIPE).stdout
        if actual.decode().strip() != sha:
            raise ValueError("Git source did not match its pin")
        with tempfile.TemporaryFile() as archive:
            git("archive", sha, *paths, stdout=archive)
            archive.seek(0)
            with tarfile.open(fileobj=archive) as tree:
                # Internal links are used by Strat skills and architecture aliases.
                # The data filter rejects escaping links, devices and special files.
                destination.mkdir(parents=True, exist_ok=True)
                tree.extractall(destination, filter="data")


def stage(request, root, draft=None, custom=None):
    validate_spec(request)
    arm = request.get("arm")
    key = request.get("profile", "strat")
    profile = get_profile(key)
    expected_runner = EPIC_RUNNER_PIN if key == "epic" else RUNNER_PIN
    if (arm not in ("base", "candidate") or request.get("target") != request[arm]
            or request["config"] != profile.config or request["runner"] != expected_runner):
        raise ValueError("Unsupported eval recipe or arm")
    if "custom_case" in request and custom_case_info(custom) != request["custom_case"]:
        raise ValueError("Custom case does not match its recorded digest")
    project = root / "project"
    fetch(profile.repository, request[arm], project)
    if request.get("mode") == "drafts":
        if (not draft or len(draft) > MAX_DRAFT_BYTES
                or draft_digest(draft) != request["draft_sha256"][arm]):
            raise ValueError("Draft did not match its recorded digest")
        target = project / profile.skill
        if target.is_symlink() or target.resolve() != target or not target.is_file():
            raise ValueError("Pinned target is not a regular SKILL.md")
        target.write_bytes(draft)
    # Always discard any candidate-owned eval configuration, hooks and judges.
    overlay = project / "eval"
    if overlay.is_symlink() or overlay.is_file():
        overlay.unlink()
    elif overlay.is_dir():
        shutil.rmtree(overlay)
    if key == "epic":
        fetch(profile.repository, request["definition"], project,
              profile.config, "eval/scripts", "eval/shared")
        dataset = project / "eval/cases"
        if custom is not None:
            context_tree = root / "epic-context"
            fetch(profile.repository, request["dataset"], context_tree, EPIC_CONTEXT)
            shutil.copytree(context_tree / EPIC_CONTEXT, dataset / CUSTOM_CASE_ID / ".context")
        else:
            fetch(profile.repository, request["dataset"], project,
                  *(f"eval/cases/{case}" for case in request["cases"]))
        dataset_reference = "cases"
    else:
        fetch(profile.repository, request["definition"], project, "eval")
        assets = project / "eval/.assets"
        fetch(SOURCES["rubric"], request["rubric"], assets / "assess-strat")
        fetch(SOURCES["context"], request["context"], assets / "architecture-context", "architecture")
        dataset = project / "eval/dataset/cases"
        if dataset.exists():
            shutil.rmtree(dataset)
        dataset.mkdir(parents=True)
        if custom is None:
            candidates = root / "dataset"
            subset = [f"dataset/public-v1/{case}" for case in request["cases"]]
            fetch(SOURCES["dataset"], request["dataset"], candidates, *subset)
            for case in request["cases"]:
                source = candidates / "dataset/public-v1" / case
                if not (source / "input.yaml").is_file():
                    raise ValueError("Requested case is not in the pinned public dataset")
                shutil.copytree(source, dataset / case)
            shutil.rmtree(candidates)
        dataset_reference = "dataset/cases"
        if not (assets / "assess-strat/scripts/agent_prompt.md").is_file():
            raise ValueError("Pinned rubric is missing the scorer prompt")
    if custom is not None:
        write_custom_case(dataset / CUSTOM_CASE_ID, key, custom)
    if any(not (dataset / case / "input.yaml").is_file() for case in request["cases"]):
        raise ValueError("Requested case is missing from the pinned dataset")
    fetch(SOURCES["harness"], request["harness"], root / "harness", "agent_eval", "skills/eval-run")
    config_path = project / request["config"]
    config = yaml.safe_load(config_path.read_text())
    if config.get("name") != profile.run_name or config.get("skill"):
        raise ValueError("Pinned definition does not use the expected eval run layout")
    config["dataset"]["path"] = dataset_reference
    config.setdefault("models", {}).update(skill=request["skill_model"],
                                           subagent=request["subagent_model"],
                                           judge=request["judge_model"])
    for judge in config.get("judges", []):
        if judge.get("model"):
            judge["model"] = request["judge_model"]
        if isinstance(judge.get("agent"), dict) and judge["agent"].get("model"):
            judge["agent"]["model"] = request["judge_model"]
    if request.get("custom_case", {}).get("has_criteria"):
        add_custom_judge(config, request["judge_model"])
    config_path.write_text(yaml.safe_dump(config, sort_keys=False))


def sandbox_spec(image, environment):
    from openshell._proto import openshell_pb2, sandbox_pb2

    policy = sandbox_pb2.SandboxPolicy(
        version=1,
        filesystem=sandbox_pb2.FilesystemPolicy(
            include_workdir=True,
            read_only=["/usr", "/lib", "/proc", "/dev/urandom", "/app", "/etc"],
            read_write=["/sandbox", "/tmp", "/dev/null"],
        ),
        landlock=sandbox_pb2.LandlockPolicy(compatibility="hard_requirement"),
    )
    rule = policy.network_policies["strat-model-relay"]
    rule.name = "strat-model-relay"
    for binary in (
        "/usr/local/bin/claude", "/usr/local/bin/node",
        "/usr/local/lib/node_modules/@anthropic-ai/claude-code/bin/claude.exe",
        "/usr/local/bin/python3", "/usr/local/bin/python3.13", "/usr/local/bin/python",
    ):
        rule.binaries.add(path=binary)
    endpoint = rule.endpoints.add(
        host="model-relay.ai-pipeline.svc.cluster.local", protocol="rest",
        enforcement=sandbox_pb2.NETWORK_ENFORCEMENT_MODE_ENFORCE,
        access=sandbox_pb2.NETWORK_ACCESS_PRESET_FULL,
    )
    endpoint.ports.append(8080)
    endpoint.allowed_ips.append("10.43.0.0/16")
    return openshell_pb2.SandboxSpec(
        environment=environment, template=openshell_pb2.SandboxTemplate(image=image), policy=policy)


def run_harness(client, name, request, source, inference_env=None):
    """Upload staged inputs and run each harness stage with a bounded RPC."""
    def run(command, *, stage_name, timeout=60, stdin=None, env=None):
        print(f"Strat {request['arm']}: {stage_name}", flush=True)
        event = {"create workspace": "creating_workspace", "unpack inputs": "unpacking_inputs",
                 "workspace": "preparing_cases", "execute": "executing", "collect": "collecting",
                 "score": "judging", "retrieve scores": "retrieving_scores"}[stage_name]
        emit(event, request["arm"])
        result = client.exec(name, command, workspace=WORKSPACE,
                             timeout_seconds=timeout, stdin=stdin, env=env)
        if result.exit_code:
            raise RuntimeError(f"{stage_name} failed with exit code {result.exit_code}")
        return result.stdout

    run(["mkdir", "-p", ROOT], stage_name="create workspace")
    with tempfile.TemporaryFile() as archive:
        with tarfile.open(fileobj=archive, mode="w:gz") as tar:
            for item in ("project", "harness"):
                tar.add(source / item, arcname=item)
        if archive.tell() > 96 * 1024 * 1024:
            raise ValueError("Staged inputs exceed the sandbox upload limit")
        archive.seek(0)
        while chunk := archive.read(512 * 1024):
            result = client.exec(name, ["/bin/sh", "-c", f"cat >> {ROOT}/input.tar.gz"],
                                 stdin=chunk, workspace=WORKSPACE, timeout_seconds=30)
            if result.exit_code:
                raise RuntimeError("Could not upload staged inputs")
    run(["tar", "-xzf", f"{ROOT}/input.tar.gz", "-C", ROOT], stage_name="unpack inputs")
    project = f"{ROOT}/project"
    scripts = f"{ROOT}/harness/skills/eval-run/scripts"
    config = request["config"]
    run_id = f"breadboard-{name}"
    profile = get_profile(request.get("profile", "strat"))
    run_dir = f"{ROOT}/runs/{profile.run_name}/{run_id}"

    def step(script, *args, timeout=60):
        env = None
        if script in ("execute", "score"):
            env = dict(inference_env or {})
            if request.get("relay_run_id"):
                role = "execution" if script == "execute" else "judging"
                label = relay_label(request["relay_run_id"], request["arm"], role)
                env["ANTHROPIC_CUSTOM_HEADERS"] = f"x-shim-run-id: {label}"
                env["BREADBOARD_EVAL_RELAY_LABEL"] = label
        launcher = ("-m", "src.dashboard.eval_harness_entry") if script in ("execute", "score") else ()
        return run(["/bin/sh", "-c", 'cd "$1" && shift && exec "$@"', "strat",
                    project, PYTHON, *launcher, f"{scripts}/{script}.py", *args],
                   stage_name=script, timeout=timeout,
                   env=env)

    paths = ("--config", config, "--run-id", run_id)
    limits = stage_timeouts(request)
    prepared = json.loads(step("workspace", *paths, "--json", "--cases", *request["cases"],
                               timeout=limits["workspace"]))
    if {case["case_id"] for case in prepared["cases"]} != set(request["cases"]):
        raise ValueError("Harness staged a different case set")
    workspace = prepared["workspace"]
    if not workspace.startswith("/tmp/agent-eval/"):
        raise ValueError("Unexpected harness workspace")
    args = (*paths, "--workspace", workspace, "--output", run_dir)
    step("execute", *args, "--model", request["skill_model"],
         "--subagent-model", request["subagent_model"], "--parallelism", "1", timeout=limits["execute"])
    step("collect", *args, timeout=limits["collect"])
    step("score", "judges", *paths, timeout=limits["score"])
    return run(["cat", f"{run_dir}/summary.yaml"], stage_name="retrieve scores")


def delete_sandbox(client, name):
    import grpc

    try:
        client.delete(name, workspace=WORKSPACE, allow_missing=True)
    except grpc.RpcError as exc:
        if exc.code() != grpc.StatusCode.DEADLINE_EXCEEDED:
            raise
        # The gateway may finish deletion after the call deadline. Verify
        # actual removal instead of losing a completed arm to an RPC timeout.
    client.wait_deleted(name, workspace=WORKSPACE, timeout_seconds=60)


def execute(request, destination, draft=None, custom=None):
    from openshell import SandboxClient

    relay = relay_environment(os.environ)
    inference_env = {key: relay[key] for key in ("ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY")}
    # The sandbox spec is stored by the gateway. Provide the key only to the
    # two commands that need inference, never as part of the persisted spec.
    env = dict(HOME="/sandbox", PATH="/app/.venv/bin:/usr/local/bin:/usr/bin:/bin",
               PYTHONPATH=f"{ROOT}/harness:/app", AGENT_EVAL_RUNS_DIR=f"{ROOT}/runs")
    image = os.environ["BREADBOARD_STRAT_SANDBOX_IMAGE"]
    endpoint = "openshell.openshell-system.svc.cluster.local:8080"
    name = "strat-arm-" + uuid.uuid4().hex[:9]
    start = time.monotonic()
    standalone = request.get("profile") == "standalone"
    if standalone:
        validate_spec(request)
        if (custom_case_info(custom) != request["custom_case"]
                or draft_digest(draft) != request["draft_sha256"][request["arm"]]):
            raise ValueError("Standalone inputs did not match their digests")
        env["PYTHONPATH"] = "/app"
    with tempfile.TemporaryDirectory(prefix="strat-inputs-") as temporary:
        source = Path(temporary)
        if not standalone:
            emit("staging", request["arm"])
            stage(request, source, draft, custom)
        emit("sandbox_starting", request["arm"])
        client = SandboxClient(endpoint, tls=None, timeout=30.0)
        try:
            client.create(workspace=WORKSPACE, name=name, spec=sandbox_spec(image, env),
                          labels={"breadboard.io/managed": "true", "breadboard.io/eval": request.get("profile", "strat")})
            client.wait_ready(name, workspace=WORKSPACE, timeout_seconds=300)
            emit("sandbox_ready", request["arm"])
            if standalone:
                emit("text_scoring", request["arm"])
                result = client.exec(name, [PYTHON, "-m", "src.dashboard.eval_standalone"],
                                     workspace=WORKSPACE, timeout_seconds=330, env=inference_env,
                                     stdin=json.dumps({"request": request, "draft": draft.decode("utf-8"),
                                                       "custom": custom}, ensure_ascii=False).encode("utf-8"))
                if result.exit_code:
                    raise RuntimeError("Standalone execution or judging failed")
                summary = result.stdout
            else:
                summary = run_harness(client, name, request, source, inference_env)
        finally:
            try:
                emit("sandbox_cleanup", request["arm"])
                delete_sandbox(client, name)
            finally:
                client.close()
    (destination / "summary.yaml").write_text(summary)
    (destination / "receipt.json").write_text(json.dumps({
        "provenance": request, "duration_seconds": round(time.monotonic() - start, 3),
    }))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    request = json.loads(args.request.read_text())
    draft = sys.stdin.buffer.read(MAX_ARM_INPUT_BYTES + 1) if request.get("mode") == "drafts" else None
    custom = None
    if "custom_case" in request:
        payload = json.loads(draft)
        draft = payload["draft"].encode("utf-8")
        custom = payload["custom"]
    execute(request, args.output, draft, custom)


if __name__ == "__main__":
    main()
