#!/usr/bin/env python3
"""Bug bash analysis pipeline — AI-driven RHOAIENG bug evaluation."""

import sys
import asyncio
from pathlib import Path

from dotenv import load_dotenv

from src.cli.cli import parse_args
from src.cli.phases import main

import os

# All model traffic goes through Model Relay. Two routes reach it:
# - on a host: the Messages API, ANTHROPIC_BASE_URL=https://relay-api.<domain>
#   with a relay key in ANTHROPIC_API_KEY (see .env.template);
# - in the cluster: the relay's Vertex interface, PIPELINE_MODEL_RELAY_URL and
#   PIPELINE_MODEL_RELAY_PROJECT with the mounted relay credential, applied
#   below the same way the dashboard applies them to job pods.
env_path = Path(__file__).parent / ".env"
if env_path.exists():
    load_dotenv(dotenv_path=env_path)

if os.getenv("PIPELINE_MODEL_RELAY_URL"):
    os.environ.setdefault("ANTHROPIC_VERTEX_BASE_URL", os.environ["PIPELINE_MODEL_RELAY_URL"])
    if os.getenv("PIPELINE_MODEL_RELAY_PROJECT"):
        os.environ["ANTHROPIC_VERTEX_PROJECT_ID"] = os.environ["PIPELINE_MODEL_RELAY_PROJECT"]
        os.environ.setdefault("GOOGLE_CLOUD_PROJECT", os.environ["PIPELINE_MODEL_RELAY_PROJECT"])

if not (os.getenv("ANTHROPIC_BASE_URL") or os.getenv("ANTHROPIC_VERTEX_BASE_URL")):
    print(
        "Error: no Model Relay route configured.\n"
        "\n"
        f"Create {env_path} from .env.template with ANTHROPIC_BASE_URL and a relay\n"
        "ANTHROPIC_API_KEY, or set PIPELINE_MODEL_RELAY_URL in the cluster.\n"
        "Breadboard does not call Vertex or Anthropic directly.",
        file=sys.stderr,
    )
    sys.exit(1)


if __name__ == "__main__":
    args = parse_args()
    try:
        asyncio.run(main(args))
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        sys.exit(130)
    except Exception as e:
        print(f"\nError: {e}", file=sys.stderr)
        sys.exit(1)
