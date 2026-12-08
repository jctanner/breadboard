from pathlib import Path
import runpy
import os
import json
import sys
import tempfile
import subprocess
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]
ROUTES = runpy.run_path(str(ROOT / "deploy/occ/reconcile-chat-route.py"))


def render_slack(domain):
    with patch.dict("os.environ", {"BREADBOARD_DOMAIN": domain}):
        data = subprocess.check_output([str(ROOT / "deploy/slack/install.sh"), "--render"], text=True)
    return {doc["kind"]: doc for doc in yaml.safe_load_all(data)}


class ProfileTest(unittest.TestCase):
    def test_slack_manifest_is_domain_aware_and_qe_is_optional(self):
        local = render_slack("local")
        site = render_slack("bb.internal")
        pod = site["Deployment"]["spec"]["template"]["spec"]
        env = {entry["name"]: entry for entry in pod["containers"][0]["env"]}
        assert env["PUBLIC_URL"]["value"] == "https://slack.bb.internal"
        assert env["EMU_QE_READ_TOKEN"]["valueFrom"]["secretKeyRef"]["optional"]
        assert "EMU_ADMIN_TOKEN" not in env
        assert pod["volumes"][0]["persistentVolumeClaim"]["claimName"] == "slack-emulator-data"
        assert site["Service"]["spec"]["selector"] == {"app": "slack-emulator"}
        image = pod["containers"][0]["image"]
        pin = (ROOT / "deploy/slack/upstream-revision").read_text().strip()
        assert image.startswith(f"localhost/breadboard-slack-emulator:{pin[:12]}-")
        assert pod["initContainers"][0]["image"] == image
        assert local["Deployment"]["spec"]["template"]["spec"]["containers"][0]["image"] == image


    def test_slack_render_rejects_invalid_domain(self):
        with patch.dict("os.environ", {"BREADBOARD_DOMAIN": "bb..internal"}):
            run = subprocess.run([str(ROOT / "deploy/slack/install.sh"), "--render"], capture_output=True)
        assert run.returncode != 0
        assert not run.stdout


    def test_standalone_slack_seed_is_idempotent_and_has_no_bot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            fake = root / "kubectl"
            fake.write_text(
                "#!" + sys.executable + "\n"
                "import pathlib, sys\n"
                "saved = pathlib.Path(__file__).with_name('seed.json')\n"
                "if 'create' in sys.argv: saved.write_text(sys.stdin.read())\n"
                "elif 'get' in sys.argv and saved.exists():\n"
                " import base64, json\n"
                " data = json.loads(saved.read_text())['stringData']\n"
                " print(json.dumps({'data': {k:base64.b64encode(v.encode()).decode() for k,v in data.items()}}))\n"
            )
            fake.chmod(0o755)
            env = os.environ | {"PATH": directory + os.pathsep + os.environ["PATH"]}
            cmd = [sys.executable, str(ROOT / "deploy/slack/provision.py"), "default", "workspace",
                   "--owner-email", "operator@example.invalid"]
            stdout = subprocess.check_output(cmd, env=env, text=True)
            seed = (root / "seed.json").read_text()
            fixture = json.loads(json.loads(seed)["stringData"]["fixture.json"])["workspaces"][0]
            assert "apps" not in fixture and "channels" not in fixture
            owner = fixture["users"][0]
            assert owner["email"] == "operator@example.invalid" and owner["owner"] is True
            assert owner["password"] not in stdout
            subprocess.check_output(cmd, env=env)
            assert (root / "seed.json").read_text() == seed

    def test_assistant_config_uses_only_model_relay_and_exact_secret_ref(self):
        renderer = runpy.run_path(str(ROOT / "deploy/occ/assistant/render.py"))
        config = renderer["configuration"]("bb.internal")["values"]
        model = config["agents"]["defaults"]["model"]
        assert model == {"primary": "anthropic/claude-haiku-5-5", "fallbacks": []}
        provider = config["models"]["providers"]["anthropic"]
        assert provider["baseUrl"] == "https://relay-api.bb.internal"
        assert [m["id"] for m in provider["models"]] == ["claude-haiku-5-5"]
        suffix = "12345678-1234-4123-8123-123456789abc"
        agent = renderer["agent"]("cfg_" + suffix, "ns_" + suffix, "sec_" + suffix)
        assert agent["harnessAuth"]["source"] == {
            "kind": "secret", "namespaceId": "ns_" + suffix, "id": "sec_" + suffix,
        }
        assert set(agent["initialWorkspaceFiles"]) == {"AGENTS.md", "SOUL.md", "IDENTITY.md", "USER.md"}

    def test_occ_service_name_matches_pinned_driver(self):
        assert ROUTES["revision_service"](
            "agt_2a91b62c-a9bc-4f34-8b4e-fcb953412381",
            "rev_a554c069-a861-41fb-a766-33eb50e559ef",
        ) == "chat-63c95e9ac967-rev-2bdc75d935fd"


    def test_chat_policy_selects_only_one_scoped_rule(self):
        expected = {"openclaw.dev/workload-role": "gateway", "openclaw.dev/agent": "agent"}
        labels = {**expected, "openclaw.dev/revision": "old"}
        policy = {"metadata": {"name": "proxy"}, "spec": {"egress": [
            {"to": [{"podSelector": {"matchLabels": {"k8s-app": "kube-dns"}}}]},
            {"to": [{"podSelector": {"matchLabels": labels}}]},
        ]}}
        path, current = ROUTES["selector_path"](policy, "egress", expected)
        assert path == "/spec/egress/1/to/0/podSelector/matchLabels"
        assert current["openclaw.dev/revision"] == "old"
        policy["spec"]["egress"].append(policy["spec"]["egress"][-1])
        with self.assertRaisesRegex(SystemExit, "Expected one exact"):
            ROUTES["selector_path"](policy, "egress", expected)
