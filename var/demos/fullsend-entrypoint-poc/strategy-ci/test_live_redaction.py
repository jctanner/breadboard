import base64
import json
import os
from pathlib import Path
import subprocess

SCRIPT = Path(__file__).with_name('redact-artifacts.py')


def test_stream_masks_credentials_without_trimming():
    credential = {'type': 'authorized_user', 'refresh_token': 'refresh-test-sensitive',
                  'client_secret': 'client-test-sensitive'}
    env = {**os.environ, 'TEST_CREDENTIAL_JSON': json.dumps(credential),
           'JIRA_USER': 'bot', 'JIRA_TOKEN': 'jira-test-sensitive'}
    basic = base64.b64encode(b'bot:jira-test-sensitive').decode()
    line = 'x' * 100000
    text = '\n'.join([line, credential['refresh_token'], credential['client_secret'], basic, 'last'])
    result = subprocess.run(['python3', str(SCRIPT), '--stream'], input=text,
                            text=True, capture_output=True, env=env, check=True)
    assert result.stdout == line + '\n[REDACTED]\n[REDACTED]\n[REDACTED]\nlast'


def test_stream_masks_the_relay_key_but_not_the_rfe_key():
    env = {**os.environ, 'MODEL_RELAY_API_KEY': 'sk-oai-relay-test-sensitive',
           'RFE_KEY': 'RHAIRFE-12345'}
    result = subprocess.run(['python3', str(SCRIPT), '--stream'],
        input='sk-oai-relay-test-sensitive RHAIRFE-12345', text=True,
        capture_output=True, env=env, check=True)
    assert result.stdout == '[REDACTED] RHAIRFE-12345'
