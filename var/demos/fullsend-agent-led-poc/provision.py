#!/usr/bin/env python3
"""Provision this POC's Model Relay key as a masked GitLab CI variable.

All model traffic goes through Model Relay. This issues a key for client
`fullsend-agent-led-poc` in relay project `breadboard` (MaaS token, 90 days,
catalog access; the project's routing picks the upstream account) and stores
it in the masked `MODEL_RELAY_API_KEY` variable of the strat-pipeline
project, scoped to the jobs' `fullsend-agent-led-poc` environment.

An existing masked variable whose key still authenticates is kept; with
--rotate, or when it no longer works, this client's earlier relay keys are
revoked and a new one is stored. The relay admin key is read from its
Kubernetes Secret in memory; no key value is printed or passed as an argument.

Environment: as publish.py (GITLAB_ADMIN_USER, GITLAB_ADMIN_PASSWORD,
GITLAB_CA_FILE, optional BREADBOARD_DOMAIN), plus RELAY_CA_FILE (default
GITLAB_CA_FILE).

Adapted from var/demos/fullsend-claude-workflow/provision.py.
"""
import argparse
import base64
import json
import os
import subprocess
from urllib.parse import quote

import httpx

from publish import DOMAIN, PROJECT, gitlab_session

RELAY_PROJECT = 'breadboard'
CLIENT = 'fullsend-agent-led-poc'
ENVIRONMENT = 'fullsend-agent-led-poc'
VARIABLE = 'MODEL_RELAY_API_KEY'


def relay_admin_key():
    secret = json.loads(subprocess.check_output([
        'kubectl', '-n', 'ai-pipeline', 'get', 'secret', 'model-relay-admin', '-o', 'json']))
    return base64.b64decode(secret['data']['admin-api-key']).decode().strip()


def check(response, what):
    # Never include response bodies or request headers in errors.
    if not response.is_success:
        raise RuntimeError(f'{what}: HTTP {response.status_code}')
    return response.json() if response.content else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--rotate', action='store_true', help='issue a new key even if the current one works')
    args = parser.parse_args()
    ca = os.environ.get('RELAY_CA_FILE', os.environ['GITLAB_CA_FILE'])
    with httpx.Client(verify=os.environ['GITLAB_CA_FILE'], timeout=60) as gitlab, \
            httpx.Client(base_url=f'https://relay.{DOMAIN}/api/private/v1', verify=ca, timeout=30,
                         headers={'Authorization': 'Bearer ' + relay_admin_key()}) as relay, \
            httpx.Client(base_url=f'https://relay-api.{DOMAIN}', verify=ca, timeout=30) as relay_api:
        base, headers = gitlab_session(gitlab)
        pid = check(gitlab.get(base + '/projects/' + quote(PROJECT, safe=''), headers=headers),
                    'GET project')['id']
        variable = f'{base}/projects/{pid}/variables/{VARIABLE}'
        scope = {'filter[environment_scope]': ENVIRONMENT}
        existing = gitlab.get(variable, headers=headers, params=scope)
        if existing.status_code not in (200, 404):
            raise RuntimeError(f'GET {VARIABLE}: HTTP {existing.status_code}')
        credentials = f'/projects/{RELAY_PROJECT}/credentials'
        ours = [r for r in check(relay.get(credentials, params={'limit': 500}), 'list relay keys').get('items', [])
                if r.get('client_id') == CLIENT]
        if existing.status_code == 200 and not args.rotate:
            item = existing.json()
            works = item.get('value') and relay_api.get(
                '/v1/models', headers={'x-api-key': item['value']}).status_code == 200
            if item.get('masked') and works:
                print(json.dumps({'variable': VARIABLE, 'action': 'kept', 'environment_scope': ENVIRONMENT}))
                return
        issued = check(relay.post(credentials, json={
            'client_id': CLIENT, 'token_type': 'maas', 'name': 'Agent-led Fullsend POC GitLab',
            'expiresIn': '90d', 'models': [], 'backends': ['anthropic'], 'catalog_models': True,
            'vertex_catalog_models': False, 'mock_adc': False, 'exchange_only': False}), 'issue relay key')
        body = {'value': issued['api_key'], 'variable_type': 'env_var', 'masked': True,
                'protected': False, 'environment_scope': ENVIRONMENT}
        try:
            if existing.status_code == 200:
                check(gitlab.put(variable, headers=headers, params=scope, json=body), f'PUT {VARIABLE}')
            else:
                check(gitlab.post(f'{base}/projects/{pid}/variables', headers=headers,
                                  json={'key': VARIABLE, **body}), f'POST {VARIABLE}')
        except Exception:
            relay.delete(f"{credentials}/{issued['key_id']}")
            raise
        for row in ours:
            relay.delete(f"{credentials}/{row['key_id']}")
        print(json.dumps({'variable': VARIABLE, 'action': 'issued', 'relay_project': RELAY_PROJECT,
                          'client_id': CLIENT, 'key_id': issued['key_id'], 'masked': True,
                          'environment_scope': ENVIRONMENT, 'revoked': [r['key_id'] for r in ours]}))


if __name__ == '__main__':
    main()
