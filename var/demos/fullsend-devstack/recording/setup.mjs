// Chapters 0–2 of the CC-144 demo: cold open, architecture and K3s, the tour.
// Read-only: no model calls, no state changes. Each chapter is its own clip.
//
//   node setup.mjs [outdir]        (default ~/.cache/fullsend-demo-video/setup-<stamp>)
//   ONLY=ch2 node setup.mjs        film one chapter
import fs from 'fs';
import path from 'path';
import { recorder, sh, sleep, URL, githubAdminPassword, relayAdminKey, fullsendReady } from './lib.mjs';

const HERE = path.dirname(new globalThis.URL(import.meta.url).pathname);
const REPO = path.resolve(HERE, '../../../..');
const stamp = new Date().toISOString().replace(/[-:]/g, '').slice(0, 15);
const OUT = process.argv[2] || path.join(process.env.HOME, `.cache/fullsend-demo-video/setup-${stamp}`);
const ONLY = process.env.ONLY;
const want = name => !ONLY || ONLY.split(',').includes(name);

const AT_A_GLANCE = fs.readFileSync(path.join(REPO, 'docs/fullsend-integration.md'), 'utf8').match(/```mermaid\n([\s\S]*?)```/)[1];

// Drawn for this demo from the live stack (namespaces, services and routing as deployed
// on corsair, 2026-12-02); shown with an "illustration" tag.
const TOPOLOGY = `graph LR
    you(["Browser · git · CLI<br/>*.testbox.local"]) -->|HTTPS| proxy
    subgraph k3s["One K3s node"]
        subgraph aip["namespace ai-pipeline"]
            proxy["ingress-proxy<br/>TLS: cert-manager,<br/>internal name-constrained CA"]
            gh["GitHub emulator<br/>REST · GraphQL · Git · Apps · Actions"]
            runner["Actions runners"]
            mint["Fullsend Mint"]
            relay["Model Relay"]
            dash["Breadboard and<br/>Fullsend dashboards"]
            more["Jira · GitLab emulators<br/>markovd · Observatory · MLflow"]
            sb["Agent sandboxes<br/>(Sandbox objects)"]
        end
        subgraph osh["namespace openshell-system"]
            gw["OpenShell gateway"]
        end
    end
    proxy --> gh & dash & relay & more
    gh -->|"queues jobs"| runner
    runner -->|"OIDC → token"| mint
    runner -->|"create sandbox"| gw --> sb
    sb -->|"inference"| relay
    relay ==>|"the only route out<br/>for model calls"| up["Upstream model account"]`;

const BOUNDARY = `graph LR
    subgraph k3s["Inside the cluster"]
        job["Actions job"] -->|"OIDC assertion"| mint["Fullsend Mint<br/>enrolled repo? Fullsend's workflow?"]
        mint -->|"1-hour token<br/>one role · one repo"| agent["Agent in its sandbox"]
        agent -->|"labels · comments · PRs"| gh["GitHub emulator"]
        agent -->|"inference with a relay key<br/>(per project, revocable)"| relay["Model Relay"]
        relay --- vol[("relay volume<br/>the only copy of the<br/>upstream credential")]
    end
    relay ==>|"upstream credential"| cloud["Google Vertex"]`;

const r = await recorder(OUT);
const P = r.page;
try {
  // --- 0 · Cold open -------------------------------------------------------------------
  if (want('ch0')) {
    await r.clip('ch0-cold-open');
    await r.slide('Fullsend · on one machine',
      'One issue, every agent role, nothing leaves the box but model calls',
      'Triage, code, review and fix, run by Fullsend\'s own workflows against a GitHub emulator on a single K3s node. No github.com, and no cloud credential in any agent, runner or job.');
    await r.hold(9000);
    await r.done();
  }

  // --- 1 · Architecture and K3s --------------------------------------------------------------
  if (want('ch1')) {
    await r.clip('ch1-architecture');
    // Set without drawing: the terminal page below brings it in at its own cut.
    Object.assign(r.state, { step: '1 · Architecture', title: 'One K3s node runs the whole stack', sub: 'Real kubectl output from corsair, the machine recording this.', tag: '' });
    r.log('caption', '1 · Architecture | One K3s node runs the whole stack');
    await r.terminal('corsair · K3s', [
      { cmd: 'kubectl get nodes', holdMs: 2500 },
      { cmd: 'kubectl get pods -n ai-pipeline --field-selector=status.phase=Running', show: 'kubectl get pods -n ai-pipeline --field-selector=status.phase=Running', holdMs: 5000 },
      { cmd: 'kubectl get pods -n openshell-system', holdMs: 2500 },
    ], { lineDelay: 35 });
    await r.hold(1500);

    await r.scene({ step: '1 · Architecture', title: 'How the pieces connect', sub: 'Every *.testbox.local name ends at one ingress proxy; certificates come from an internal CA that can only sign names in this domain.', tag: 'Illustration · drawn from the live stack' }, () => r.mermaid(TOPOLOGY, { label: 'Breadboard on K3s' }));
    await r.hold(16000);

    await r.scene({ step: '1 · Architecture', title: 'Who provides what', sub: 'Breadboard provides the forge, runners, mint and sandbox controller; Fullsend provides the shim, dispatch and agent harnesses.', tag: 'Illustration · docs/fullsend-integration.md' }, () => r.mermaid(AT_A_GLANCE, { label: 'Fullsend on Breadboard, at a glance' }));
    await r.hold(16000);

    await r.scene({ step: '1 · Architecture', title: 'The credential boundary', sub: 'Agents get a one-hour, one-role, one-repo GitHub token, and reach models only through the relay.', tag: 'Illustration · drawn from the live stack' }, () => r.mermaid(BOUNDARY, { label: 'Tokens and inference' }));
    await r.hold(14000);
    await r.done();
  }

  // --- 2 · Tour ---------------------------------------------------------------------------------
  if (want('ch2')) {
    // Sign in to the GitHub emulator before filming (the admin pages need it).
    await r.go(`${URL('github')}/ui/login`);
    await P.fill('#username', 'admin');
    await P.fill('#password', await githubAdminPassword());
    await Promise.all([P.waitForURL(u => !u.pathname.endsWith('/login'), { timeout: 15000 }).catch(() => {}), P.press('#password', 'Enter')]);
    await sleep(1500);

    await r.clip('ch2-tour');
    await r.scene({ step: '2 · Tour', title: 'System status: every built-in service, checked live', sub: 'Each row is an in-cluster address, probed when the page loads.' }, () => r.go(`${URL('dashboard')}/system-status`));
    await r.hold(5000); await r.scroll(420, 16, 140); await r.hold(5000); await r.scroll(420, 12, 140); await r.hold(4000);

    await r.scene({ step: '2 · Tour', title: 'The ticket browser', sub: 'Issues and pull requests from the Jira, GitHub and GitLab emulators in one list.' }, () => r.go(`${URL('dashboard')}/`));
    await r.hold(5000);

    await r.scene({ step: '2 · Tour', title: 'The GitHub emulator', sub: 'fullsend-ai/fullsend is mirrored here; repositories call its reusable workflows exactly as they would on GitHub.' }, () => r.go(`${URL('github')}/ui/fullsend-ai/fullsend`));
    await r.hold(4500); await r.scroll(600, 14, 140); await r.hold(2500);

    await r.scene({ step: '2 · Tour', title: 'Each Fullsend role is a GitHub App', sub: 'Triage, coder, review and the rest: separate identities, separate installation tokens.' }, () => r.go(`${URL('github')}/ui/_admin/apps`));
    await r.hold(6000);

    await r.scene({ step: '2 · Tour', title: 'Self-hosted Actions runners, in the cluster', sub: 'Two agent runners take every job labelled fullsend, in every repository; a third stands in for hosted CI.' }, () => r.go(`${URL('github')}/ui/_admin/runners`));
    await r.hold(5000);

    await r.scene({ step: '2 · Tour', title: 'The Fullsend dashboard', sub: 'A read-only view of Actions runs and their jobs, agent pods and events. It finds repositories by itself.' }, async () => { await r.go(`${URL('fullsend')}/#actions`); await fullsendReady(P); });
    await r.hold(6000);
    await r.cut(async () => { await P.click('text=Running agents').catch(() => {}); await fullsendReady(P); });
    await r.hold(3500);
    await r.cut(async () => { await P.click('text=Mint enrolment').catch(() => {}); await fullsendReady(P); });
    await r.hold(3500);

    await r.scene({ step: '2 · Tour', title: 'Model Relay', sub: 'The single gateway for inference: projects, keys, upstream accounts and usage.' }, () => r.go(`${URL('relay')}/admin/`));
    await r.hold(2000);
    const key = await relayAdminKey();
    await r.cut(async () => {                                 // a password input: dots only
      await P.fill('#admin-key', key);
      await P.press('#admin-key', 'Enter');
      await P.waitForSelector('button[data-view="projects"]', { state: 'visible', timeout: 15000 }).catch(() => {});
      await sleep(800);
    });
    await r.hold(2500);
    await r.cut(async () => { await P.click('button[data-view="projects"]').catch(() => {}); await sleep(800); });
    await r.hold(5000);

    await r.scene({ step: '2 · Tour', title: 'How one call is relayed', sub: 'The client authenticates to the relay; the relay authenticates to Google.', tag: 'Illustration · from the relay docs' },
      () => r.mermaid(fs.readFileSync(path.join(HERE, 'relay-sequence.mmd'), 'utf8'), { label: 'One inference call' }));
    await r.hold(30000);
    await r.done();
  }
} catch (e) {
  r.log('stopped:', e.stack || e.message);
  process.exitCode = 1;
} finally {
  await r.close();
}
r.log('output', OUT);
