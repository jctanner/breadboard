"""relay-harness.py removes every Vertex path and points Claude at Model Relay."""
import importlib.util
from pathlib import Path

import yaml

SPEC = importlib.util.spec_from_file_location('relay_harness', Path(__file__).with_name('relay-harness.py'))

# The shape of the pinned strat-creator 02ad362 harness, trimmed.
HARNESS = {
    'entrypoint': {'command': ['scripts/strategy-entrypoint.sh', '${RFE_KEY}'], 'stream_format': 'none'},
    'policy': 'policies/strategy.yaml', 'model': 'claude-opus-4-6',
    'providers': ['vertex-ai'],
    'host_files': [{'src': '${GOOGLE_APPLICATION_CREDENTIALS}', 'dest': '/tmp/.gcp-credentials.json'},
                   {'src': '/etc/gitlab-runner/certs/ca.crt', 'dest': '/tmp/gitlab-ca.crt'}],
    'openshell': {'profiles': ['profiles/fullsend-vertex-ai.yaml']},
    'env': {'sandbox': {'JIRA_TOKEN': '${JIRA_TOKEN}', 'CLAUDE_CODE_USE_VERTEX': '1',
                        'ANTHROPIC_VERTEX_PROJECT_ID': '${ANTHROPIC_VERTEX_PROJECT_ID}',
                        'CLOUD_ML_REGION': 'global', 'GOOGLE_APPLICATION_CREDENTIALS': '/tmp/.gcp-credentials.json'}},
}
POLICY = {'version': 1, 'network_policies': {'local_services': {
    'name': 'strat-creator-services',
    'endpoints': [{'host': 'jira.local', 'port': 443, 'tls': 'skip'}],
    'binaries': [{'path': '**/claude'}, {'path': '**/node'}]}}}


def test_harnesses_use_the_relay_and_nothing_reaches_vertex(tmp_path, monkeypatch):
    monkeypatch.setenv('BREADBOARD_DOMAIN', 'testbox.local')
    module = importlib.util.module_from_spec(SPEC)
    SPEC.loader.exec_module(module)
    fullsend = tmp_path / '.fullsend'
    for folder in ('harness', 'policies', 'profiles'):
        (fullsend / folder).mkdir(parents=True)
    for name in ('strategy', 'batch-discover'):
        (fullsend / 'harness' / f'{name}.yaml').write_text(yaml.safe_dump(HARNESS))
    (fullsend / 'policies/strategy.yaml').write_text(yaml.safe_dump(POLICY))
    (fullsend / 'profiles/fullsend-vertex-ai.yaml').write_text('id: fullsend-vertex-ai\n')

    report = module.configure(fullsend)

    assert report['relay'] == 'https://relay-api.testbox.local'
    for name in ('strategy', 'batch-discover'):
        text = (fullsend / 'harness' / f'{name}.yaml').read_text()
        harness = yaml.safe_load(text)
        assert 'VERTEX_PROJECT' not in text and 'GOOGLE_APPLICATION_CREDENTIALS' not in text
        assert harness['providers'] == [] and 'openshell' not in harness
        assert harness['host_files'] == [{'src': '/etc/gitlab-runner/certs/ca.crt', 'dest': '/tmp/gitlab-ca.crt'}]
        sandbox = harness['env']['sandbox']
        assert sandbox['CLAUDE_CODE_USE_VERTEX'] == '0'
        assert sandbox['ANTHROPIC_BASE_URL'] == 'https://relay-api.testbox.local'
        assert sandbox['ANTHROPIC_API_KEY'] == '${MODEL_RELAY_API_KEY}'
        assert sandbox['NODE_EXTRA_CA_CERTS'] == '/tmp/gitlab-ca.crt'
        assert sandbox['JIRA_TOKEN'] == '${JIRA_TOKEN}'
    services = yaml.safe_load((fullsend / 'policies/strategy.yaml').read_text())['network_policies']['local_services']
    assert {'host': 'relay-api.testbox.local', 'port': 443, 'tls': 'skip'} in services['endpoints']
    assert {'path': '**/claude.exe'} in services['binaries']
    assert not list((fullsend / 'profiles').glob('*vertex*'))
    # Idempotent: a second pass changes nothing.
    before = {p: p.read_text() for p in fullsend.rglob('*.yaml')}
    module.configure(fullsend)
    assert before == {p: p.read_text() for p in fullsend.rglob('*.yaml')}
