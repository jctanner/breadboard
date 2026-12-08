# Slack–OCC bridge

One Socket Mode bot for one Slack workspace and channel, backed by one
OpenClaw agent. An `app_mention` opens or continues an agent conversation
keyed to the Slack thread. The reply goes back to that thread. No inbound
listener, Hooksink, Slack credential in the agent, or direct model call.

The bridge uses the Python Slack SDK directly so it can commit accepted
events to SQLite before acknowledging their Socket Mode envelopes. Slack
redeliveries are deduplicated by event ID, including after restart. The
single worker processes turns in arrival order. An uncertain model or
reply outcome is logged and not retried automatically. Queued events
survive restart. This favors avoiding duplicate turns over guaranteed
replies after a partial failure.

## Build and test

From the Breadboard root:

```sh
podman build -t localhost/breadboard-slack-occ-bridge:dev src/slack-occ-bridge
```

For tests, install the hash-pinned `requirements.txt` into a Python 3.13
environment. Run `python -m unittest discover -s src/slack-occ-bridge -v`.
The socket test uses local fake Slack and agent endpoints, not a live bot.

## Configure

| Setting | Value |
| --- | --- |
| `SLACK_API_URL` | Slack or emulator Web API base, including `/api/`. Set the emulator's advertised Socket Mode URL so it is reachable from the bridge. |
| `SLACK_TEAM_ID`, `SLACK_CHANNEL_ID` | The exact workspace and channel to accept. |
| `SLACK_APP_TOKEN`, `SLACK_BOT_TOKEN` | App token with `connections:write` and bot token with `app_mentions:read` and `chat:write`. Subscribe to `app_mention` and invite the bot to the channel. |
| `AGENT_CHAT_MODE`, `AGENT_CHAT_URL` | Prefer `occ` with OCC's full `/agents/<id>/chat` URL when that route is enabled. For the existing embedded pilot without OCC private chat routing, use `openclaw` with the private Gateway's full `/v1/chat/completions` URL. |
| `AGENT_CHAT_TOKEN` | An OCC service key with exact-Agent `operate`, or that agent's gateway password in direct mode. Direct mode bypasses OCC's HTTP-chat authorization and audit and should stay private to the pilot. |
| `BRIDGE_DB` | SQLite path, default `/data/inbox.sqlite3`. |
| `BRIDGE_CA_FILE` | Optional PEM CA bundle for private HTTPS/WSS endpoints. |

Token settings accept a corresponding `_FILE` instead of an environment
value. Mount them from Kubernetes Secrets. Run one replica with a writable
volume at `/data` for UID 10001. In direct mode, grant egress to the agent
Gateway and ingress from just the bridge. Restrict who can post in the chosen
Slack channel to people authorized to use the agent. The bridge invokes it as
one service identity, not as the individual Slack author.

This is an opt-in bridge subproject, not a K3s deployment. The SQLite queue
contains pending prompt text. It clears that field after processing and keeps
event IDs as deduplication records. Treat the volume as private. Do not mount
the same database in multiple running bridge instances.
