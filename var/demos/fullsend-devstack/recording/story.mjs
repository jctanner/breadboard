// Chapters 3–9 of the CC-144 demo: one repository, one issue, one pull request.
// These change state (org, repo, onboarding, relay project) and, from chapter 4,
// run agents that call models through Model Relay.
//
//   ONLY=ch3 node story.mjs [outdir]     film chapters one at a time; state carries over
//
// Chapter 3 starts from nothing: run ../reset_demos.py --yes first (it does that itself
// with RESET=1).
import fs from 'fs';
import path from 'path';
import { spawn } from 'child_process';
import { recorder, sh, sleep, URL, REPO, githubLogin, relayLogin, fullsendReady } from './lib.mjs';

const DEMO = path.join(REPO, 'var/demos/fullsend-devstack');
const OWNER = 'demos', NAME = 'envguard', REPOSITORY = `${OWNER}/${NAME}`;
const stamp = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15);
const OUT = process.argv[2] || path.join(process.env.HOME, `.cache/fullsend-demo-video/story-${stamp}`);
const ONLY = (process.env.ONLY || 'ch3').split(',');
const want = n => ONLY.includes(n);
const STATE = path.join(OUT, 'story-state.json');            // issue/PR numbers between chapters
const story = fs.existsSync(STATE) ? JSON.parse(fs.readFileSync(STATE, 'utf8')) : {};
const save = () => fs.writeFileSync(STATE, JSON.stringify(story, null, 1));

// GitHub emulator REST, through curl with the stack CA and the development admin token
// (never shown). Node's own HTTPS does not trust the internal CA.
const CA = path.join(process.env.HOME, '.cache/fullsend-demo-video/work/ca.crt');
let TOKEN = null;
async function gh(apiPath, { method = 'GET', body } = {}) {
  if (!TOKEN) {
    TOKEN = (await sh(`kubectl -n ai-pipeline get deploy github-emulator -o jsonpath='{range .spec.template.spec.containers[0].env[*]}{.name}={.value}{"\\n"}{end}' | sed -n 's/^GITHUB_EMULATOR_DEFAULT_ADMIN_TOKEN=//p'`)).out.trim();
    await sh(`mkdir -p $(dirname ${CA}) && kubectl -n ai-pipeline get configmap internal-ca-cert -o jsonpath='{.data.ca\\.crt}' > ${CA}`);
  }
  const data = body ? `--data-binary @- ` : '';
  const res = await new Promise(resolve => {
    const p = spawn('curl', ['-s', '--cacert', CA, '-X', method, '-H', `Authorization: token ${TOKEN}`, '-H', 'Accept: application/json',
      ...(body ? ['-H', 'Content-Type: application/json', '--data-binary', '@-'] : []), `${URL('github')}/api/v3${apiPath}`]);
    let out = ''; p.stdout.on('data', d => out += d);
    if (body) p.stdin.write(JSON.stringify(body)); p.stdin.end();
    p.on('close', () => resolve(out));
  });
  try { return JSON.parse(res); } catch { return null; }
}

// Wait for the run whose Route picked `stage` (event `event`, created after `since`),
// film the run page and then the agent job's live log, fast-forwarded until it ends.
async function followStage({ stage, event, since, step, runTitle, runSub, jobTitle, jobSub, ff = 15, during, inside = false, exclude = [], waitMax = 180, optional = false, brief = false }) {
  let run = null, job = null;
  r.log('waiting for', stage, 'run on', event);
  await r.speed(ff);
  for (let i = 0; i < waitMax && !job; i++) {
    const runs = (await gh(`/repos/${REPOSITORY}/actions/runs?per_page=15`))?.workflow_runs || [];
    for (const candidate of runs.filter(x => x.event === event && Date.parse(x.created_at) >= since - 5000 && !exclude.includes(x.id)).sort((a, b) => a.id - b.id)) {
      const jobs = (await gh(`/repos/${REPOSITORY}/actions/runs/${candidate.id}/jobs`))?.jobs || [];
      const route = jobs.find(j => j.name === 'Route');
      const agent = jobs.find(j => j.name === stage);
      if (route?.status === 'completed' && agent && agent.conclusion !== 'skipped') { run = candidate; job = agent; break; }
    }
    if (!job) await sleep(5000);
  }
  await r.speed(1);
  if (!job) { if (optional) { r.log('no', stage, 'run appeared'); return null; } throw new Error(`no ${stage} run appeared`); }
  r.log(stage, 'run', run.id, 'job', job.id);
  if (!brief) {
    await r.scene({ step, title: runTitle, sub: runSub }, () => r.go(`${URL('github')}/ui/${REPOSITORY}/actions/runs/${run.id}`));
    await r.hold(6000);
  }
  if (inside) await insideTheJob(step, job);
  await r.scene({ step, title: jobTitle, sub: jobSub }, () => r.go(`${URL('github')}/ui/${REPOSITORY}/actions/jobs/${job.id}`));
  await r.hold(2500);
  await r.speed(ff);
  const started = Date.now();
  let status = job.status, conclusion = job.conclusion, didDuring = false;
  while (status !== 'completed') {
    await P.evaluate(() => window.scrollTo(0, document.body.scrollHeight)).catch(() => {});
    if (during && !didDuring && Date.now() - started > 8000) { didDuring = true; await during(); }
    await sleep(4000);
    const j = await gh(`/repos/${REPOSITORY}/actions/jobs/${job.id}`);
    status = j?.status || status; conclusion = j?.conclusion || conclusion;
  }
  await sleep(3000);
  await P.evaluate(() => window.scrollTo(0, document.body.scrollHeight)).catch(() => {});
  await r.speed(1);
  await r.term([]);
  r.log(stage, 'job', job.id, 'concluded', conclusion, 'after', Math.round((Date.now() - started) / 1000), 's');
  // Superseded: a newer run in the same concurrency group (cancel-in-progress) took over.
  if (conclusion === 'cancelled') {
    await r.scene({ step, title: `${stage} superseded by a newer run`, sub: 'Same concurrency group with cancel-in-progress: the older job is cancelled and the newer one carries on, as on GitHub.' });
    await r.hold(4000);
    return followStage({ stage, event, since: Date.parse(run.created_at), step, ff, during, brief, exclude: [...exclude, run.id],
      runTitle: 'The run that superseded it', runSub: runSub, jobTitle, jobSub });
  }
  await r.scene({ step, title: `${stage} job: ${conclusion}`, sub: `Real time ${Math.round((Date.now() - started) / 60000 * 10) / 10} minutes, shown fast-forwarded.` });
  await r.hold(brief ? 1500 : 3000);
  const key = story[stage.toLowerCase()] && stage === 'Review' ? 'rereview' : stage.toLowerCase();
  story[key] = { run: run.id, job: job.id, conclusion, started };
  (story.stages ||= []).push({ stage, run: run.id, job: job.id, conclusion, started, ended: Date.now() }); save();
  return { run, job, conclusion };
}

// The live sandbox: the Sandbox object for this repository's run, its pod's containers, and
// the network policy that leaves the agent's workload with no egress of its own.
const sandboxCard = () => r.runCard(
  `S=$(kubectl -n ai-pipeline get sandbox -o name --sort-by=.metadata.creationTimestamp | grep fs- | tail -1); echo "$S"; ` +
  `kubectl -n ai-pipeline get "$S" -o jsonpath='{.spec.podTemplate.spec.containers[*].name}{"\\n"}' | sed 's/^/containers: /'; ` +
  `kubectl -n ai-pipeline get networkpolicy openshell-sandbox-workloads -o jsonpath='egress rules for workload pods: {.spec.egress}{"\\n"}' | sed 's/: $/: none/'`,
  { header: ['$ kubectl get sandbox -n ai-pipeline   # this run\'s sandbox, live'], keep: 8 });

// Shown at 1x before the agent's log is tailed: how the runner, OpenShell and the sandbox fit.
async function insideTheJob(step, job) {
  await r.scene({ step, title: 'Inside one agent job', sub: 'The runner asks OpenShell for a sandbox; the agent inside has no network of its own.', tag: 'Illustration · from the live stack and the job log' },
    () => r.mermaid(fs.readFileSync(path.join(DEMO, 'recording/runner-openshell.mmd'), 'utf8'), { label: 'The runner and OpenShell' }));
  await r.hold(24000);
  await r.scene({ step, title: 'The same steps, in this job\'s log', sub: 'Providers for this role, a run-scoped inference provider, then the sandbox: created, bootstrapped, scanned, connected.' },
    async () => {      // wait for the lines inside the cut, so no idle log top is filmed
      await r.go(`${URL('github')}/ui/${REPOSITORY}/actions/jobs/${job.id}`);
      for (let i = 0; i < 20 && !(await r.scrollToText('Ensuring run-scoped provider')); i++) await sleep(3000);
    });
  await r.hold(6000);
  await r.scroll(500, 14, 160);
  await r.hold(6000);
}

async function mintCard(role) {
  await r.runCard(`python3 ${DEMO}/mint_audit.py ${REPOSITORY} ${role}`, { header: [`$ mint_audit.py ${REPOSITORY} ${role}   # the Mint's last audit line, no token data`], keep: 22 });
}

async function mintEnrolled(repo) {
  const r = await sh(`kubectl get --raw "/api/v1/namespaces/ai-pipeline/services/https:fullsend-mint-dev:8080/proxy/v1/status"`);
  try { return (JSON.parse(r.out).per_repo_wif_repos || []).includes(repo); } catch { return false; }
}

const r = await recorder(OUT);
const P = r.page;
try {
  // --- 3 · From nothing to an onboarded repository -----------------------------------------
  if (want('ch3')) {
    if (process.env.RESET === '1') { const z = await sh(`python3 ${DEMO}/reset_demos.py --yes --relay`); r.log('reset:', z.out.trim().replace(/\n/g, ' / ')); }
    await githubLogin(r);
    await r.clip('ch3-onboard');

    await r.scene({ step: '3 · Onboard', title: 'Start from nothing: create an organisation', sub: 'In the GitHub emulator\'s site administration, as on GitHub Enterprise.' },
      () => r.go(`${URL('github')}/ui/_admin/organizations`));
    await r.hold(1500);
    await P.type('input[placeholder="Organization login"]', OWNER, { delay: 110 });
    await r.hold(800);
    await P.click('button:has-text("Create organization")');
    await r.hold(3000);

    await r.scene({ step: '3 · Onboard', title: 'A public repository in it', sub: `${REPOSITORY}: a small CLI that checks .env files against a schema.` },
      () => r.go(`${URL('github')}/ui/new?owner=${OWNER}`));
    await r.hold(1200);
    await P.type('label:has-text("Repository name") input', NAME, { delay: 90 });
    await P.type('label:has-text("Description") input', 'Check .env files against a schema before they reach production', { delay: 25 });
    await r.hold(1500);
    await r.cut(async () => { await P.click('button:has-text("Create repository")'); await P.waitForURL(u => u.pathname.includes(`/${REPOSITORY}`), { timeout: 15000 }).catch(() => {}); await sleep(800); });
    await r.hold(2500);

    await r.scene({ step: '3 · Onboard', title: 'The code arrives the ordinary way: git over HTTPS', sub: 'Clone, add the project, commit, push, against the emulator\'s Git transport.' });
    const push = await r.runCard(`${DEMO}/push_envguard.sh`, { keep: 14 });
    if (push.code) throw new Error('git push failed');
    await r.hold(2500);
    await r.term([]);
    await r.go(`${URL('github')}/ui/${REPOSITORY}`);
    await r.hold(3000); await r.scroll(700, 16, 140); await r.hold(2500);

    await r.scene({ step: '3 · Onboard', title: 'Onboard the repository to Fullsend', sub: 'The dashboard runs Fullsend\'s own setup command against the emulator, with Model Relay as its inference gateway.' },
      () => r.go(`${URL('dashboard')}/admin`));
    await r.hold(1500);
    await P.type('#onboard-repo', REPOSITORY, { delay: 70 });
    await r.hold(800);
    await P.click('#onboard-button');
    await r.speed(8);
    await P.waitForFunction(() => { const b = document.getElementById('onboard-result'); return b && !/Running fullsend github setup/.test(b.textContent) && b.textContent.trim().length > 0; }, null, { timeout: 600000 });
    await r.speed(1);
    const result = await P.textContent('#onboard-result');
    r.log('onboard result:', result.replace(/\s+/g, ' ').slice(0, 400));
    await P.evaluate(() => document.getElementById('onboard-result')?.scrollIntoView({ block: 'center' }));
    await r.hold(6000);
    if (!/enrolled/i.test(result)) r.log('WARNING: onboarding result does not mention mint enrolment');
    const pr = (result.match(/pull request #(\d+)/) || [])[1] || '1';
    story.onboardingPr = Number(pr); save();

    await r.scene({ step: '3 · Onboard', title: 'Enrolled with the Mint, per repository', sub: 'As upstream: organisation membership earns nothing; each repository is enrolled on its own.' },
      async () => { await r.go(`${URL('fullsend')}/#mint`); await fullsendReady(P); });
    for (let i = 0; i < 40 && !(await mintEnrolled(REPOSITORY)); i++) { if (i === 0) await r.speed(15); await sleep(5000); }
    await r.speed(1);
    await r.cut(() => P.reload({ waitUntil: 'networkidle' }).catch(() => {}));
    r.log('mint enrolled:', await mintEnrolled(REPOSITORY));
    await r.hold(5000);

    await r.scene({ step: '3 · Onboard', title: `The onboarding pull request: the shim workflow and .fullsend/`, sub: 'A maintainer reviews and merges it; after that, the repository is live.' },
      () => r.go(`${URL('github')}/ui/${REPOSITORY}/pulls/${pr}/files`));
    await r.hold(3000); await r.scroll(1400, 24, 150); await r.hold(2000);
    await r.go(`${URL('github')}/ui/${REPOSITORY}/pulls/${pr}`);
    await r.hold(2500);
    await r.cut(async () => { await P.click('button:has-text("Merge pull request")'); await P.waitForSelector('text=successfully merged', { timeout: 15000 }).catch(() => {}); await sleep(600); });
    await r.hold(3500);

    // Relay: a project for this demo, and a key for the repository.
    await r.scene({ step: '3 · Onboard', title: 'A Model Relay project for this demo', sub: 'Its own keys and its own usage, routed to the upstream account gcp-strat-creator-evals.' },
      () => r.go(`${URL('relay')}/admin/`));
    await r.hold(1500);
    await relayLogin(r);
    await r.cut(async () => { await P.click('button[data-view="projects"]'); await sleep(600); });
    await r.hold(1500);
    await r.cut(async () => { await P.click('#add-project'); await sleep(500); });
    await P.type('#project-id', 'demos', { delay: 90 });
    await P.type('#project-name', 'Fullsend demos', { delay: 50 });
    await P.selectOption('#project-profile', 'gcp-strat-creator-evals');
    await r.hold(2500);
    await r.cut(async () => { await P.click('#project-form button[type="submit"]'); await sleep(1200); });
    await r.hold(3000);

    await r.scene({ step: '3 · Onboard', title: 'Issue a relay key for the repository', sub: 'A project-scoped key that can be revoked. Shown masked here; it goes straight into the repository\'s secrets.' },
      async () => { await P.click('button[data-view="tokens"]'); await sleep(500); await P.selectOption('#token-project', 'demos').catch(() => {}); await sleep(800); });
    await r.hold(1500);
    await r.cut(async () => { await P.click('#issue-token'); await sleep(500); });
    await P.selectOption('#token-type', 'maas');
    await P.type('#token-name', 'envguard Fullsend agents', { delay: 35 });
    await P.fill('#token-expiry', '90d');
    await P.type('#token-client', 'envguard-fullsend', { delay: 50 });
    await P.check('#token-catalog');
    await r.hold(2500);
    // Mask the one-time secret before it can be drawn. The console's CSP forbids injected
    // <style>, but setting the element's style from script is allowed.
    await P.evaluate(() => { const e = document.getElementById('issued-secret'); e.style.setProperty('-webkit-text-security', 'disc', 'important'); e.style.setProperty('color', '#7a8597', 'important'); });
    await r.cut(async () => { await P.click('#token-submit'); await P.waitForFunction(() => document.getElementById('issued-secret')?.value, null, { timeout: 15000 }); await sleep(600); });
    await r.tag('Key masked for the recording');
    await r.hold(3500);
    const key = await P.evaluate(() => document.getElementById('issued-secret').value);
    await r.runCard(`cd ${DEMO} && uv run -q --with pynacl python3 set_repo_secret.py ${REPOSITORY} FULLSEND_INFERENCE_GATEWAY_API_KEY`,
      { header: [`$ set_repo_secret.py ${REPOSITORY} FULLSEND_INFERENCE_GATEWAY_API_KEY  # key from the dialog, via stdin`], input: key });
    await r.hold(4000);
    await r.cut(async () => { await P.click('[data-close="secret-dialog"]').catch(() => {}); await sleep(500); });
    await r.tag(''); await r.term([]);
    await r.hold(2500);
    await r.done();
  }

  // --- 4 · Triage ----------------------------------------------------------------------------
  if (want('ch4')) {
    await githubLogin(r);
    await r.clip('ch4-triage');
    const issue = fs.readFileSync(path.join(DEMO, 'issue.md'), 'utf8');
    const title = issue.match(/title: "(.*)"/)[1];
    const body = issue.replace(/^---[\s\S]*?---\n/, '');
    await r.scene({ step: '4 · Triage', title: 'A user reports a bug', sub: 'Filed as an ordinary GitHub issue on demos/envguard.' },
      () => r.go(`${URL('github')}/ui/${REPOSITORY}/issues/new`));
    await r.hold(1000);
    await P.type('label:has-text("Title") input', title, { delay: 30 });
    await P.fill('textarea[placeholder="Leave a comment"]', body);
    await r.hold(5000);
    const since = Date.now();
    await r.cut(async () => { await P.click('button:has-text("Submit new issue")'); await P.waitForURL(u => /\/issues\/\d+$/.test(u.pathname), { timeout: 15000 }); await sleep(800); });
    story.issue = Number(P.url().match(/issues\/(\d+)/)[1]); save();
    await r.hold(4000);
    await followStage({ stage: 'Triage', event: 'issues', since, step: '4 · Triage',
      runTitle: 'One shim run per event; Route picks the stage', runSub: 'Every role is a job in the same workflow. Route chose Triage; the other roles skip.',
      jobTitle: 'The triage agent, live', jobSub: 'Mint token for the triage role, then OpenShell starts the agent in a sandbox. Read-only GitHub access.',
      during: sandboxCard, inside: true });
    await r.scene({ step: '4 · Triage', title: 'The token triage ran with', sub: 'The Mint\'s audit line: one role, one repository, one hour. Nothing else.' });
    await mintCard('triage');
    await r.hold(9000); await r.term([]);
    await r.scene({ step: '4 · Triage', title: 'Triage\'s verdict', sub: 'Labels and a comment from fullsend-triage[bot]: the cause, and ready-to-code.' },
      () => r.go(`${URL('github')}/ui/${REPOSITORY}/issues/${story.issue}`));
    await r.hold(3000); await r.scroll(900, 20, 160); await r.hold(4000); await r.scroll(900, 20, 160); await r.hold(4000);
    await r.done();
  }

  // --- 5 · Code ---------------------------------------------------------------------------------
  if (want('ch5')) {
    await r.clip('ch5-code');
    const res = await followStage({ stage: 'Code', event: 'issues', since: story.triage?.started || Date.now() - 600000, step: '5 · Code',
      runTitle: 'ready-to-code starts the next run', runSub: 'The label is the hand-off: Route picks Code this time.',
      jobTitle: 'The code agent, live', jobSub: 'The first stage that can write: only code and fix get the write-capable GitHub profile.' });
    await r.scene({ step: '5 · Code', title: 'The token code ran with', sub: 'Same Mint, a different role: contents and pull requests write, for this repository only.' });
    await mintCard('coder');
    await r.hold(9000); await r.term([]);
    const pulls = (await gh(`/repos/${REPOSITORY}/pulls?state=all&per_page=20`)) || [];
    const pr = pulls.filter(x => /coder|code/.test(x.user?.login || '')).sort((a, b) => b.number - a.number)[0];
    if (!pr) throw new Error('no pull request from the code agent');
    story.pr = pr.number; story.prOpened = Date.parse(pr.created_at); save();
    await r.scene({ step: '5 · Code', title: `Pull request #${pr.number} from ${pr.user.login}`, sub: 'Linked to the issue, with a test for the quoted-hash case.' },
      () => r.go(`${URL('github')}/ui/${REPOSITORY}/pulls/${pr.number}`));
    await r.hold(4000);
    await r.go(`${URL('github')}/ui/${REPOSITORY}/pulls/${pr.number}/files`);
    await r.hold(3000); await r.scroll(1200, 26, 170); await r.hold(3000); await r.scroll(1200, 26, 170); await r.hold(3000);
    await r.done();
  }

  // --- 6 · Review -----------------------------------------------------------------------------
  if (want('ch6')) {
    await r.clip('ch6-review');
    await followStage({ stage: 'Review', event: 'pull_request', since: story.prOpened || Date.now() - 600000, step: '6 · Review', ff: 30,
      runTitle: 'Opening the pull request starts review', runSub: 'A separate App and identity from the author: no agent approves its own work.',
      jobTitle: 'The review agent, live', jobSub: 'Reads the diff and the issue, assesses risk, then reviews.' });
    await r.scene({ step: '6 · Review', title: 'The review', sub: 'A risk assessment first, then the review itself, from fullsend-review[bot].' },
      () => r.go(`${URL('github')}/ui/${REPOSITORY}/pulls/${story.pr}`));
    await r.hold(3000); await r.scroll(1000, 22, 170); await r.hold(5000); await r.scroll(1000, 22, 170); await r.hold(5000);
    await r.done();
  }

  // --- 7 · Fix, until the loop stops by itself -------------------------------------------
  // jtanner's choice: let review ↔ fix iterate until Fullsend stops it (its fix-iteration
  // cap, an approval, or a fix that changes nothing).
  if (want('ch7')) {
    await githubLogin(r);
    await r.clip('ch7-fix');
    const reviewsOf = async () => ((await gh(`/repos/${REPOSITORY}/pulls/${story.pr}/reviews`)) || []).filter(x => /review/.test(x.user?.login || ''));
    const headOf = async () => (await gh(`/repos/${REPOSITORY}/pulls/${story.pr}`))?.head?.sha;
    let reviews = await reviewsOf();
    let last = reviews.at(-1);
    r.log('last review state', last?.state);
    await r.scene({ step: '7 · Fix', title: `The review: ${last?.state === 'CHANGES_REQUESTED' ? 'changes requested' : (last?.state || 'none').toLowerCase()}`, sub: 'On a pull request a bot opened, that alone starts the fix role.' },
      () => r.go(`${URL('github')}/ui/${REPOSITORY}/pulls/${story.pr}`));
    await r.hold(2500); await r.scroll(1600, 30, 150); await r.hold(2500);
    story.loop = []; save();
    for (let round = 1; round <= 8 && last?.state === 'CHANGES_REQUESTED'; round++) {
      const brief = round > 1;
      const head = await headOf();
      const fix = await followStage({ stage: 'Fix', event: 'pull_request_review', since: Date.parse(last.submitted_at) - 2000, step: `7 · Fix · round ${round}`,
        ff: brief ? 30 : 15, brief, waitMax: 60, optional: true,
        runTitle: 'Changes requested on a bot\'s pull request: fix starts by itself', runSub: 'No human in the loop. Fullsend counts fix commits and stops at its cap.',
        jobTitle: `The fix agent, round ${round}`, jobSub: 'It reads the review and pushes a commit to the same branch.' });
      if (!fix) { story.loop.push({ round, stop: 'no fix run started' }); save(); break; }
      const newHead = await headOf();
      story.loop.push({ round, fix: fix.job.id, conclusion: fix.conclusion, pushed: newHead !== head }); save();
      if (newHead === head) { r.log('fix pushed nothing'); break; }
      if (!brief) {
        await r.scene({ step: `7 · Fix · round ${round}`, title: 'The fix commit', sub: 'Pushed by the fix agent to the pull request\'s branch.' },
          () => r.go(`${URL('github')}/ui/${REPOSITORY}/pulls/${story.pr}/commits`));
        await r.hold(4000);
      }
      const rr = await followStage({ stage: 'Review', event: 'pull_request', since: story.stages.at(-1).started - 5000, step: `7 · Fix · round ${round}`,
        ff: brief ? 60 : 30, brief, waitMax: 90, optional: true,
        runTitle: 'The new commit triggers review again', runSub: 'Same review agent, the updated diff.',
        jobTitle: `Re-review, round ${round}`, jobSub: '' });
      if (!rr) { story.loop.at(-1).stop = 'no re-review'; save(); break; }
      reviews = await reviewsOf(); last = reviews.at(-1);
      story.loop.at(-1).review = last?.state; save();
      r.log('round', round, 'review', last?.state);
    }
    // Wait briefly for a fix that Fullsend declines (cap): its run concludes without a commit.
    await r.scene({ step: '7 · Fix', title: 'Where the loop stopped', sub: `${story.loop.length} fix round(s). ${last?.state === 'APPROVED' ? 'The review approved.' : 'Fullsend stopped the loop; merging stays a human decision.'}` },
      () => r.go(`${URL('github')}/ui/${REPOSITORY}/pulls/${story.pr}`));
    await r.hold(3000); await r.scroll(4000, 60, 140); await r.hold(5000);
    await r.scene({ step: '7 · Fix', title: 'Every run, in one table', sub: 'The Fullsend dashboard: each event, the role Route chose, and the roles that skipped.' },
      async () => { await r.go(`${URL('fullsend')}/#actions`); await fullsendReady(P); });
    await r.hold(4000); await r.scroll(1800, 30, 150); await r.hold(4000);
    await r.done();
  }

  // --- 8 · Model Relay, the credential boundary --------------------------------------------
  if (want('ch8')) {
    await r.clip('ch8-relay');
    Object.assign(r.state, { step: '8 · Model Relay', title: 'What the cluster actually holds', sub: 'Secret names and the non-secret shape of one credential. No values.', tag: '' });
    r.log('caption', '8 · Model Relay | What the cluster actually holds');
    await r.terminal('corsair · what the workloads hold', [
      { show: "kubectl get secrets -n ai-pipeline | grep -i -E 'gcp|google|vertex|relay|anthropic'",
        cmd: "kubectl get secrets -n ai-pipeline --no-headers | grep -i -E 'gcp|google|vertex|relay|anthropic' | awk '{printf \"%-28s %s\\n\", $1, $2}'", holdMs: 4000 },
      { show: "kubectl get secret gcp-credentials-relay -o jsonpath='{.data.credentials\\.json}' | base64 -d   # fields type, token_url, audience",
        cmd: "kubectl -n ai-pipeline get secret gcp-credentials-relay -o jsonpath='{.data.credentials\\.json}' | base64 -d | python3 -c 'import sys,json;c=json.load(sys.stdin);print(json.dumps({k:c[k] for k in (\"type\",\"token_url\",\"audience\")},indent=1))'", holdMs: 6000 },
      { show: `GET /api/v3/repos/${REPOSITORY}/actions/secrets   # secret names only`,
        cmd: `python3 -c 'import json,sys;print("\\n".join(s["name"] for s in json.load(sys.stdin)["secrets"]))' <<< '${JSON.stringify((await gh(`/repos/${REPOSITORY}/actions/secrets`)) || { secrets: [] }).replace(/'/g, '')}'`, holdMs: 6000 },
    ], { lineDelay: 30 });
    await r.hold(2000);

    await r.scene({ step: '8 · Model Relay', title: 'Projects, routing and keys', sub: 'Each project routes to an upstream account; swapping the account changes no client key.' },
      () => r.go(`${URL('relay')}/admin/`));
    await relayLogin(r);
    await r.cut(async () => { await P.click('button[data-view="projects"]'); await sleep(800); });
    await r.hold(7000);

    await r.scene({ step: '8 · Model Relay', title: 'This run\'s calls, as the relay saw them', sub: 'Project demos: every request from triage, code, review and fix.' },
      async () => {
        await P.click('button[data-view="telemetry"]'); await sleep(800);
        await P.evaluate(() => { const s = document.getElementById('telemetry-scope'); const o = [...s.options].find(o => { try { const [p, k] = JSON.parse(o.value); return p === 'demos' && !k; } catch { return false; } }); if (o) { s.value = o.value; s.dispatchEvent(new Event('change', { bubbles: true })); } });
        await P.click('#filters button[type="submit"]').catch(() => {}); await sleep(2000);
      });
    await r.hold(5000); await r.scroll(700, 16, 150); await r.hold(5000);

    Object.assign(r.state, { step: '8 · Model Relay', title: 'Usage by stage', sub: 'Relay telemetry for project demos, within each agent job\'s own time window.', tag: '' });
    r.log('caption', '8 · Model Relay | Usage by stage');
    await r.terminal('Model Relay telemetry · project demos', [
      { show: 'relay_usage.py   # relay aggregate per agent job window', cmd: `python3 ${DEMO}/relay_usage.py ${STATE}`, holdMs: 10000 },
    ], { lineDelay: 60 });
    await r.done();
  }

  // --- 9 · Recap ------------------------------------------------------------------------------
  if (want('ch9')) {
    await r.clip('ch9-recap');
    await r.slide('Recap', 'Breadboard does it all, locally',
      'One K3s node: emulated GitHub, Jira and GitLab · Fullsend\'s own workflows on in-cluster runners · per-repository Mint tokens, one role and one hour at a time · agents in OpenShell sandboxes · one metered gateway for every model call.');
    await r.hold(12000);
    await r.done();
  }
} catch (e) {
  r.log('stopped:', e.stack || e.message);
  process.exitCode = 1;
  try { await r.done(); } catch {}
} finally {
  await r.close();
}
r.log('output', OUT);
