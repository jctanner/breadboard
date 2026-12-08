# Breadboard Slack emulator

The standard K3s deploy includes Slack at `https://slack.<BREADBOARD_DOMAIN>/`.
Set `BREADBOARD_SLACK=0` to skip it on a host. The ingress step builds its
proxy locally when Slack is enabled because the older published proxy
does not include these host routes. LAN clients should use the same DNS
and CA trust as the other Breadboard services.

- `make host-deploy-slack` installs or reconciles the emulator on an existing
  Breadboard cluster whose proxy supports the Slack route.
- `make host-rebuild-slack` rebuilds the image and rolls the emulator.
- `deploy/slack/install.sh --render` prints the effective manifest without
  applying it. `--build` imports only the pinned image.

The build archives the commit in `upstream-revision` and applies the numbered
patches without changing the checkout. It uses an existing
`checkouts/slack-emulator` when it contains the pin, or fetches just that commit
into a temporary clone. Use `SLACK_EMULATOR_CHECKOUT` for another local checkout.
The local image tag incorporates the pin and patch content.

On a fresh volume the deployment seeds a single workspace owner
(`admin@<domain>` by default, or `BREADBOARD_SLACK_ADMIN_EMAIL`). The secret
`ai-pipeline/slack-emulator-seed` contains the initial login in its
`fixture.json` key. Restarting does not reseed non-empty storage or reset a
changed login. Signups and the full test harness remain disabled. Fresh
standalone installs do not create a bot or require OCC.

## QE inspection API

To enable read-only inspection, provision the
`ai-pipeline/slack-emulator-qe-live` Secret with a `read-token` key and roll the
deployment. It becomes `EMU_QE_READ_TOKEN`, which permits only conversation
inspection. It cannot reset, seed, impersonate, send messages, or read the
general harness event logs. Use it as an Authorization bearer token.

1. Get the team ID from Slack's `auth.test` or the fixture seed response.
2. List conversations with `GET /_emu/workspaces/{team_id}/conversations`.
3. Read actual saved content with
   `GET /_emu/workspaces/{team_id}/conversations/{channel_id}/messages`.
   Add `thread_ts={parent_ts}` to isolate one thread.

Both lists accept `limit` and `cursor`. Keep filters fixed and follow
`next_cursor` until it is null. Private, archived, DM, and group DM data is
included. No public Slack-facing webhook is needed.

The optional `qe-emulator.yaml` fixture instance uses a separate in-memory
database and loopback-only pod access. Its separate `EMU_ADMIN_TOKEN` also
permits fixture writes. It does not read the main workspace.

## Existing testbox pilot

The testbox workspace and private `#relay-pilot` bot predate this installer.
Do not rerun the old direct-mode bridge provisioner on top of the live OCC
mode. The [OCC pilot](../occ/EXTERNAL-CHAT-MVP.md) and the separate
[Breadboard Assistant](../occ/assistant/README.md) document both active bots.
