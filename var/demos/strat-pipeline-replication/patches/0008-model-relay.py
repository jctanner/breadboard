"""Route the pipeline's Claude Code through Model Relay instead of Vertex.

Breadboard sends all model traffic through Model Relay. Upstream CI runs
Claude Code on Vertex with a base64 service-account key in
``GCP_SERVICE_ACCOUNT_KEY`` and the project in ``GCP_PROJECT_ID``. The mirror
instead points Claude Code at the relay's Anthropic Messages API:
``MODEL_RELAY_URL`` (the in-cluster relay, plain HTTP, so the UBI job image
needs no extra CA) and the masked relay key ``MODEL_RELAY_API_KEY``, both set
by ``scripts/bootstrap_credentials.py``. Applied after 0001 and 0002, whose
results it edits; the job logic is unchanged.
"""

from pathlib import Path


def replace_once(path: Path, old: str, new: str) -> None:
    content = path.read_text()
    if content.count(old) != 1:
        raise RuntimeError(f"expected one match in {path}: {old!r}")
    path.write_text(content.replace(old, new, 1))


def apply(root: Path) -> list[str]:
    ci = root / ".gitlab-ci.yml"
    replace_once(
        ci,
        '    CLAUDE_CODE_USE_VERTEX: "1"\n',
        '    CLAUDE_CODE_USE_VERTEX: "0"\n'
        '    ANTHROPIC_BASE_URL: "$MODEL_RELAY_URL"\n'
        '    ANTHROPIC_API_KEY: "$MODEL_RELAY_API_KEY"\n',
    )
    replace_once(ci, '    GOOGLE_APPLICATION_CREDENTIALS: "/tmp/gcp-key.json"\n', "")
    # Added by 0002 for the Vertex route; the relay needs no Google project.
    replace_once(
        ci,
        '      export ANTHROPIC_VERTEX_PROJECT_ID="${GCP_PROJECT_ID:-${ANTHROPIC_VERTEX_PROJECT_ID:-}}"\n',
        "",
    )

    setup = root / "ci-scripts/setup-claude-ci.sh"
    replace_once(
        setup,
        "# Common CI setup: create non-root user, install Claude Code, configure GCP credentials.\n",
        "# Common CI setup: create non-root user, install Claude Code. Models go\n"
        "# through Model Relay (ANTHROPIC_BASE_URL/ANTHROPIC_API_KEY), so no GCP key.\n",
    )
    replace_once(
        setup,
        'echo "$GCP_SERVICE_ACCOUNT_KEY" | base64 -d > /tmp/gcp-key.json\n'
        "chmod 644 /tmp/gcp-key.json\n",
        "",
    )

    run_claude = root / "ci-scripts/run-claude.sh"
    replace_once(
        run_claude,
        "for var in JIRA_USER GCP_PROJECT_ID GCP_SERVICE_ACCOUNT_KEY; do\n",
        "for var in JIRA_USER ANTHROPIC_BASE_URL ANTHROPIC_API_KEY; do\n",
    )

    return [".gitlab-ci.yml", "ci-scripts/setup-claude-ci.sh", "ci-scripts/run-claude.sh"]
