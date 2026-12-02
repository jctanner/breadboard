#!/usr/bin/env python3
"""Route the job's pinned strat-creator harness through Model Relay.

The pinned fork's strat-single and strat-batch harnesses call Vertex AI
directly: they mount a Google credential and a Vertex env file into the
sandbox and declare the upstream vertex-ai provider. Breadboard sends all
model traffic through Model Relay instead, so this rewrites only the routing
in the job's disposable checkout (after source.sh, before `fullsend run`):

- a local `model-relay` OpenShell profile and provider, whose ANTHROPIC_API_KEY
  is the masked MODEL_RELAY_API_KEY CI variable (a placeholder in the sandbox);
- no Google credential or Vertex env host files, and no vertex-ai provider;
- Claude Code in the sandbox uses the relay's Messages API.

Prompts, hooks, validation, Jira access and publication are unchanged.
Adapted from var/demos/fullsend-claude-workflow/ci/configure.py.
"""
import json
import os
import sys
from pathlib import Path

import yaml

AGENTS = ('strat-single', 'strat-batch')
DOMAIN = os.environ.get('BREADBOARD_DOMAIN', 'local')
RELAY = f'https://relay-api.{DOMAIN}'
# Host files that carried the Vertex route into the sandbox.
VERTEX_HOST_FILES = ('shared/gcp-vertex.env', '${GOOGLE_APPLICATION_CREDENTIALS}')


def configure(target):
    fullsend = target / '.fullsend'
    profile_dir, provider_dir = fullsend / 'profiles', fullsend / 'providers'
    profile_dir.mkdir(exist_ok=True)
    provider_dir.mkdir(exist_ok=True)
    profile = {
        'id': 'local-model-relay', 'display_name': 'model-relay', 'category': 'inference',
        'credentials': [{'name': 'ANTHROPIC_API_KEY', 'env_vars': ['ANTHROPIC_API_KEY'], 'required': True}],
        'endpoints': [{'host': f'relay-api.{DOMAIN}', 'port': 443, 'protocol': 'rest',
                       'enforcement': 'enforce',
                       'rules': [{'allow': {'method': 'GET', 'path': '/v1/models'}},
                                 {'allow': {'method': 'POST', 'path': '/v1/messages'}},
                                 {'allow': {'method': 'POST', 'path': '/v1/messages/count_tokens'}}]}],
        'binaries': ['**/claude', '**/claude.exe', '**/node', '**/python3*'],
    }
    (profile_dir / 'model-relay.yaml').write_text(yaml.safe_dump(profile, sort_keys=False))
    (provider_dir / 'model-relay.yaml').write_text(yaml.safe_dump({
        'name': 'model-relay', 'type': 'local-model-relay',
        'credentials': {'ANTHROPIC_API_KEY': '${MODEL_RELAY_API_KEY}'}}, sort_keys=False))
    for agent in AGENTS:
        path = fullsend / agent / f'{agent}.yaml'
        h = yaml.safe_load(path.read_text())
        h['host_files'] = [f for f in h.get('host_files') or [] if f.get('src') not in VERTEX_HOST_FILES]
        h['providers'] = ['model-relay']
        # The relay profile is imported from .fullsend/profiles/; listing it
        # here too would shadow it. This drops the Vertex profile URL.
        h.pop('openshell', None)
        h['env']['sandbox'].update({
            'ANTHROPIC_BASE_URL': RELAY,
            'CLAUDE_CODE_USE_VERTEX': '0',
            'CLAUDE_CODE_USE_BEDROCK': '0',
        })
        path.write_text(yaml.safe_dump(h, sort_keys=False))
    return {'relay': RELAY, 'providers': ['model-relay'], 'agents': list(AGENTS)}


if __name__ == '__main__':
    report = configure(Path(sys.argv[1]).resolve())
    output = Path(os.environ['FULLSEND_CI_ARTIFACTS_DIR'])
    (output / 'integration.json').write_text(json.dumps(report, indent=2) + '\n')
