"""Carry the comparison Relay label through harness SDK and Claude Code calls."""

import os
import runpy
import sys
from pathlib import Path


def main():
    import anthropic

    path, *args = sys.argv[1:]
    label = os.environ.get("BREADBOARD_EVAL_RELAY_LABEL")
    if label:
        base = anthropic.Anthropic

        class LabeledAnthropic(base):
            def __init__(self, *args, default_headers=None, **kwargs):
                headers = {**(default_headers or {}), "x-shim-run-id": label}
                super().__init__(*args, default_headers=headers, **kwargs)

        anthropic.Anthropic = LabeledAnthropic

        from agent_eval.agent.claude_code import ClaudeCodeRunner

        build_env = ClaudeCodeRunner._build_env

        def labeled_cli_env(self, *args, **kwargs):
            env = build_env(self, *args, **kwargs)
            current = env.get("ANTHROPIC_CUSTOM_HEADERS", "").splitlines()
            current = [line for line in current if line.partition(":")[0].strip().lower() != "x-shim-run-id"]
            env["ANTHROPIC_CUSTOM_HEADERS"] = "\n".join([*current, f"x-shim-run-id: {label}"])
            return env

        ClaudeCodeRunner._build_env = labeled_cli_env
    sys.argv = [path, *args]
    sys.path.insert(0, str(Path(path).parent))
    runpy.run_path(path, run_name="__main__")


if __name__ == "__main__":
    main()
