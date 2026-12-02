"""Checks for the agent-led POC CI fixtures (run with pytest)."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

HERE = Path(__file__).resolve().parent
CI = yaml.safe_load((HERE / 'ci' / 'gitlab-ci.yml').read_text())
FORK = HERE.parents[2] / 'checkouts.fullsend_agent_led_poc' / 'jctanner.strat-creator' / '.fullsend'


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


CONFIGURE = module('agent_led_configure', HERE / 'ci' / 'configure.py')


@pytest.fixture
def target(tmp_path):
    """The pinned fork's .fullsend, copied as the job's disposable checkout."""
    if not FORK.is_dir():
        pytest.skip('strat-creator fork checkout not present')
    shutil.copytree(FORK, tmp_path / '.fullsend', ignore=shutil.ignore_patterns('__pycache__'))
    return tmp_path


def test_jobs_and_rules():
    assert {k for k in CI if k not in ('workflow', 'default', 'stages', 'variables')} \
        == {'strat-single', 'strat-batch', 'build-dashboard'}
    assert CI['stages'] == ['strategy', 'trigger']
    assert CI['workflow']['rules'][0] == {'if': '$CI_PIPELINE_SOURCE == "push"', 'when': 'never'}
    single, batch = CI['strat-single'], CI['strat-batch']
    assert single['rules'] == [{'if': '$STRATEGY_MODE == "strat-single" && $RFE_KEY != ""'}]
    assert single['resource_group'] == 'strat-agent-led'
    assert batch['rules'] == [
        {'if': '$CI_PIPELINE_SOURCE == "schedule" && $RFE_KEY == ""'},
        {'if': '$STRATEGY_MODE == "strat-batch" && $RFE_KEY == ""'}]
    assert batch['resource_group'] == 'strat-batch'
    for job, agent in ((single, 'strat-single'), (batch, 'strat-batch')):
        assert job['image'] == 'quay.io/aipcc/agentic-ci/openshell:0.3.46'
        assert job['script'][-1] == f'bash ci-scripts/agent-led-strategy.sh {agent}'
        assert job['artifacts']['when'] == 'always'
    # The dashboard bridge follows the strategy stage and runs whenever either
    # strategy job does, as in strat-pipeline.
    bridge = CI['build-dashboard']
    assert bridge['stage'] == 'trigger' and 'script' not in bridge
    assert bridge['trigger'] == {
        'project': 'redhat/rhel-ai/agentic-ci/strat-dashboard', 'branch': 'main'}
    assert {r['if'] for r in bridge['rules']} == \
        {r['if'] for r in single['rules'] + batch['rules']}


def test_pins_and_results_target():
    v = CI['variables']
    assert v['STRAT_CREATOR_BRANCH'] == 'feat/fullsend-agent-led-strategy'
    assert len(v['STRAT_CREATOR_SHA']) == 40
    assert v['FULLSEND_VERSION'] == '0.43.0'
    assert v['FULLSEND_TARBALL_SHA256'] == \
        'e56be72bb2af7210418307e784d65a8ead4ff736540c077f75d258865e595f10'
    assert v['RESULTS_REPO_URL'] == \
        'https://gitlab.local/redhat/rhel-ai/agentic-ci/strat-pipeline-data.git'
    # No feature binary build or script-led entrypoint.
    text = (HERE / 'ci' / 'gitlab-ci.yml').read_text()
    assert 'build-fullsend' not in text and 'strategy-entrypoint' not in text


def test_scripts_parse():
    for name in ('source.sh', 'strategy.sh', 'gateway.sh'):
        subprocess.run(['bash', '-n', str(HERE / 'ci' / name)], check=True)


def test_stream_redaction_masks_tokens(tmp_path):
    env = {**os.environ, 'JIRA_TOKEN': 'sekrit-jira-token-value',
           'RESULTS_PUSH_TOKEN': 'glpat-results-token-value',
           'MODEL_RELAY_API_KEY': 'sk-oai-relay-key-value'}
    proc = subprocess.run(
        [sys.executable, str(HERE / 'ci' / 'redact.py'), '--stream'],
        input=b'a sekrit-jira-token-value b glpat-results-token-value c sk-oai-relay-key-value\n',
        capture_output=True, env=env, check=True)
    assert proc.stdout == b'a [REDACTED] b [REDACTED] c [REDACTED]\n'


def test_artifact_redaction(tmp_path):
    out = tmp_path / 'fullsend-ci-artifacts'
    out.mkdir()
    (out / 'log.txt').write_text('token=sekrit-jira-token-value\n')
    env = {**os.environ, 'CI_PROJECT_DIR': str(tmp_path),
           'JIRA_TOKEN': 'sekrit-jira-token-value'}
    proc = subprocess.run([sys.executable, str(HERE / 'ci' / 'redact.py')],
                          capture_output=True, text=True, env=env, check=True)
    assert json.loads(proc.stdout)['files_changed'] == 1
    assert (out / 'log.txt').read_text() == 'token=[REDACTED]\n'


def test_ci_defines_every_harness_variable(target):
    """Fullsend fails env validation on any referenced host variable that is
    unset, so the job must define each one (pipeline 2075/job 4036). Checked
    on the harness as configure.py leaves it, provider definitions included."""
    import re
    CONFIGURE.configure(target)
    fullsend = target / '.fullsend'
    referenced = set()
    for path in [fullsend / name / f'{name}.yaml' for name in ('strat-single', 'strat-batch')] + \
            sorted((fullsend / 'providers').glob('*.yaml')):
        referenced |= set(re.findall(r'\$\{([A-Z0-9_]+)\}', path.read_text()))
    script = (HERE / 'ci' / 'strategy.sh').read_text()
    defined_in_script = set(re.findall(r'export ([A-Z0-9_]+)=', script)) | set(
        re.findall(r' ([A-Z0-9_]+)="\$\{', script))
    # Required, checked by publish.py; MODEL_RELAY_API_KEY is set by provision.py.
    project_vars = {'JIRA_SERVER', 'JIRA_USER', 'JIRA_TOKEN', 'MODEL_RELAY_API_KEY'}
    missing = referenced - defined_in_script - project_vars - set(CI['variables'])
    assert not missing, f'harness references unset host variables: {sorted(missing)}'


def test_configure_routes_the_harness_through_model_relay(target):
    report = CONFIGURE.configure(target)
    fullsend = target / '.fullsend'
    assert report['relay'] == 'https://relay-api.local'
    provider = yaml.safe_load((fullsend / 'providers' / 'model-relay.yaml').read_text())
    assert provider == {'name': 'model-relay', 'type': 'local-model-relay',
                        'credentials': {'ANTHROPIC_API_KEY': '${MODEL_RELAY_API_KEY}'}}
    profile = yaml.safe_load((fullsend / 'profiles' / 'model-relay.yaml').read_text())
    assert [e['host'] for e in profile['endpoints']] == ['relay-api.local']
    for name in ('strat-single', 'strat-batch'):
        text = (fullsend / name / f'{name}.yaml').read_text()
        h = yaml.safe_load(text)
        assert h['providers'] == ['model-relay'] and 'openshell' not in h
        assert not [f for f in h['host_files'] if 'gcp' in f['src'] or 'GOOGLE' in f['src']]
        assert [f['dest'] for f in h['host_files']] == ['/sandbox/workspace/.env.d/local-ca.env', '/tmp/local-ca.crt']
        sandbox = h['env']['sandbox']
        assert sandbox['ANTHROPIC_BASE_URL'] == 'https://relay-api.local'
        assert sandbox['CLAUDE_CODE_USE_VERTEX'] == '0'
        for route in ('vertex-ai', 'gcp-vertex', 'ANTHROPIC_VERTEX_PROJECT_ID', 'GOOGLE_APPLICATION_CREDENTIALS'):
            assert route not in text
        # Everything unrelated to model routing is untouched.
        original = yaml.safe_load((FORK / name / f'{name}.yaml').read_text())
        for key in ('agent', 'model', 'image', 'policy', 'pre_script', 'post_script',
                    'validation_loop', 'timeout_minutes'):
            assert h[key] == original[key]
        assert h['env']['runner'] == original['env']['runner']


def test_ci_and_publishing_use_only_the_relay_key():
    script = (HERE / 'ci' / 'strategy.sh').read_text()
    assert ': "${MODEL_RELAY_API_KEY:?}"' in script
    assert 'agent-led-configure.py' in script
    assert 'VERTEX_CREDENTIALS_JSON:?' not in script and '.vertex-credentials.json' not in script
    assert 'CLOUD_ML_REGION' not in CI['variables'] and CI['variables']['BREADBOARD_DOMAIN'] == 'local'
    for job in ('strat-single', 'strat-batch'):
        assert CI[job]['environment'] == 'fullsend-agent-led-poc'
    publish = module('agent_led_publish', HERE / 'publish.py')
    assert 'MODEL_RELAY_API_KEY' in publish.REQUIRED_VARIABLES
    assert not [v for v in publish.REQUIRED_VARIABLES if 'VERTEX' in v]
    assert publish.FILES['ci-scripts/agent-led-configure.py'] == 'ci/configure.py'
    rendered = publish.render((HERE / 'ci' / 'gitlab-ci.yml').read_text(), 'testbox.local')
    assert 'https://orgpulse.testbox.local' in rendered and 'BREADBOARD_DOMAIN: testbox.local' in rendered
    assert '.local/' not in rendered.replace('testbox.local', '')
