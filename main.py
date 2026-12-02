#!/usr/bin/env python3
"""Bug bash analysis pipeline — AI-driven RHOAIENG bug evaluation."""

import sys
import asyncio
from pathlib import Path

from src.cli.cli import parse_args
from src.cli.cluster_env import configure_or_exit
from src.cli.phases import main

# No settings file: models go through Model Relay and Jira is the in-cluster
# emulator, both configured from the cluster (src/cli/cluster_env.py).
configure_or_exit()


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
