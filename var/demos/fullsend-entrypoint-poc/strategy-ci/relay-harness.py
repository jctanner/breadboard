#!/usr/bin/env python3
"""Point the pinned strat-creator harnesses at Model Relay before `fullsend run`.

All Breadboard model traffic goes through Model Relay. The pinned harness
(strat-creator 02ad362) reaches Vertex: a `vertex-ai` provider, the
`fullsend-vertex-ai` OpenShell profile and a host ADC file. This rewrites the
job's disposable target checkout only, for every harness in
`.fullsend/harness/` (including ones the diagnostics derive first):

- no Vertex provider, profile, ADC host file or Vertex sandbox variables;
- Claude Code uses the relay's Messages API, `https://relay-api.<domain>`,
  with the masked CI variable `MODEL_RELAY_API_KEY` expanded by Fullsend from
  the host environment, as the harness already does for `JIRA_TOKEN`;
- Node trusts the local CA the harness already mounts at /tmp/gitlab-ca.crt;
- the sandbox policy allows the relay host beside the other local services.

Usage: relay-harness.py <target>/.fullsend
"""
import json
import os
import sys
from pathlib import Path

import yaml

DOMAIN = os.environ.get('BREADBOARD_DOMAIN', 'local')
RELAY_HOST = f'relay-api.{DOMAIN}'
LOCAL_CA = '/tmp/gitlab-ca.crt'
VERTEX_SANDBOX_KEYS = ('CLAUDE_CODE_USE_VERTEX', 'ANTHROPIC_VERTEX_PROJECT_ID',
                       'CLOUD_ML_REGION', 'GOOGLE_APPLICATION_CREDENTIALS')


def configure_harness(path: Path) -> None:
    harness = yaml.safe_load(path.read_text())
    harness['providers'] = [p for p in harness.get('providers') or [] if p != 'vertex-ai']
    harness['host_files'] = [f for f in harness.get('host_files') or []
                             if 'GOOGLE_APPLICATION_CREDENTIALS' not in str(f.get('src', ''))]
    profiles = [p for p in (harness.get('openshell') or {}).get('profiles') or [] if 'vertex' not in p]
    if profiles:
        harness['openshell']['profiles'] = profiles
    else:
        harness.pop('openshell', None)
    sandbox = harness['env']['sandbox']
    relay = {
        'CLAUDE_CODE_USE_VERTEX': '0',
        'ANTHROPIC_BASE_URL': f'https://{RELAY_HOST}',
        'ANTHROPIC_API_KEY': '${MODEL_RELAY_API_KEY}',
        'NODE_EXTRA_CA_CERTS': LOCAL_CA,
    }
    for key in VERTEX_SANDBOX_KEYS + tuple(relay):
        sandbox.pop(key, None)
    sandbox.update(relay)
    if not any(f.get('dest') == LOCAL_CA for f in harness['host_files']):
        raise SystemExit(f'{path.name}: expected the local CA host file at {LOCAL_CA}')
    path.write_text(yaml.safe_dump(harness, sort_keys=False))


def configure_policy(path: Path) -> None:
    policy = yaml.safe_load(path.read_text())
    services = policy['network_policies']['local_services']
    if not any(e.get('host') == RELAY_HOST for e in services['endpoints']):
        # Like the other local services: clients verify the local CA, so
        # OpenShell relays the TLS connection rather than terminating it.
        services['endpoints'].append({'host': RELAY_HOST, 'port': 443, 'tls': 'skip'})
    binaries = services.setdefault('binaries', [])
    if not any(b.get('path') == '**/claude.exe' for b in binaries):
        binaries.append({'path': '**/claude.exe'})
    path.write_text(yaml.safe_dump(policy, sort_keys=False))


def configure(fullsend: Path) -> dict:
    harnesses = sorted((fullsend / 'harness').glob('*.yaml'))
    if not harnesses:
        raise SystemExit(f'no harnesses under {fullsend}/harness')
    for path in harnesses:
        configure_harness(path)
    policies = sorted({yaml.safe_load(p.read_text()).get('policy') for p in harnesses} - {None})
    for policy in policies:
        configure_policy(fullsend / policy)
    for profile in (fullsend / 'profiles').glob('*vertex*.yaml'):
        profile.unlink()
    return {'relay': f'https://{RELAY_HOST}', 'harnesses': [p.name for p in harnesses],
            'policies': policies, 'vertex': False}


if __name__ == '__main__':
    print(json.dumps(configure(Path(sys.argv[1]))))
