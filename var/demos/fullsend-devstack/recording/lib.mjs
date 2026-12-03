// Shared recorder for the CC-144 Fullsend dev-stack demo, filmed on corsair.
//
// One headless Chrome views the stack's UIs at 1920×1080 (a 1440×810 CSS
// viewport at device scale 4/3, so the UIs lay out as on a laptop but render
// sharp). The screencast delivers CSS-pixel frames unless Chrome is also
// launched with --force-device-scale-factor; without it, frames were 1440×810
// upscaled, and fine text went soft. Frames come from the Chrome DevTools Protocol screencast with their
// timestamps. Captions, a terminal card, a fast-forward badge and an
// "illustration" tag are DOM overlays drawn into the page, so they are
// captured with it. Each chapter is its own clip: clip() starts one, done()
// encodes it with libx264 at 30 fps, mapping real time to video time through
// the speed segments (1× by default, faster while waiting on agents).
//
// Adapted from var/demos/initiatives/recording/record.mjs (CC-75). Unlike
// that recorder, everything runs locally: corsair resolves *.testbox.local
// itself, so there is no SSH and no resolver rule.
import { spawn, execFile } from 'child_process';
import fs from 'fs';
import path from 'path';

const CACHE = path.join(process.env.HOME, '.cache/fullsend-demo-video');
const { chromium } = await import(process.env.PW_MODULE || path.join(CACHE, 'node/node_modules/playwright/index.mjs'));
export const FFMPEG = process.env.FFMPEG || path.join(CACHE, 'tools/ffmpeg/bin/ffmpeg');
export const MERMAID_JS = path.join(CACHE, 'node/node_modules/mermaid/dist/mermaid.min.js');
export const DOMAIN = process.env.BREADBOARD_DOMAIN || 'testbox.local';
export const URL = name => `https://${name}.${DOMAIN}`;
export const sleep = ms => new Promise(r => setTimeout(r, ms));

// --- secrets never reach a frame --------------------------------------------------------
// Applied to every line shown in a terminal card or terminal page.
const SECRET_PATTERNS = [
  /\b(gh[opsu]_)[A-Za-z0-9]{8,}/g,                 // GitHub tokens
  /\b(sk-[A-Za-z0-9-]{2,6})[A-Za-z0-9_-]{8,}/g,     // relay / Anthropic-style keys
  /\b(eyJ)[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_.-]+/g,   // JWTs (OIDC assertions)
  /("token_prefix"\s*:\s*")[^"]*/g,                // the Mint's audit field
  /("?(?:api[_-]?key|token|password|secret|private[_-]?key)"?\s*[:=]\s*"?)[^\s",}]{6,}/gi,
];
export function redact(text) {
  let out = String(text);
  for (const re of SECRET_PATTERNS) out = out.replace(re, (_, keep) => `${keep}‹redacted›`);
  return out;
}

// Width and height from a JPEG's start-of-frame marker.
function jpegSize(b) {
  for (let i = 2; i < b.length;) {
    const m = b[i + 1], len = b.readUInt16BE(i + 2);
    if (m >= 0xC0 && m <= 0xC3) return [b.readUInt16BE(i + 7), b.readUInt16BE(i + 5)];
    i += 2 + len;
  }
  return [0, 0];
}

// --- local commands -----------------------------------------------------------------------
export function sh(cmd, { cwd } = {}) {
  return new Promise(resolve => execFile('bash', ['-lc', cmd], { cwd, maxBuffer: 16 << 20 },
    (err, stdout, stderr) => resolve({ code: err ? (err.code ?? 1) : 0, out: stdout + stderr })));
}

export const REPO = path.resolve(path.dirname(new globalThis.URL(import.meta.url).pathname), '../../../..');

// The emulator's documented development admin password: from the deployment if it sets
// one, else the emulator's own default. Never logged or shown (the field is a password input).
export async function githubAdminPassword() {
  const env = await sh(`kubectl -n ai-pipeline get deploy github-emulator -o jsonpath='{range .spec.template.spec.containers[0].env[*]}{.name}={.value}{"\\n"}{end}'`);
  const set = env.out.split('\n').find(l => l.startsWith('GITHUB_EMULATOR_ADMIN_PASSWORD='));
  if (set) return set.split('=').slice(1).join('=');
  const cfg = fs.readFileSync(path.join(REPO, 'checkouts/github-emulator/src/app/config.py'), 'utf8');
  return cfg.match(/ADMIN_PASSWORD:\s*str\s*=\s*"([^"]*)"/)[1];
}
export async function relayAdminKey() {
  const r = await sh(`kubectl -n ai-pipeline get secret model-relay-admin -o jsonpath='{.data.admin-api-key}' | base64 -d`);
  return r.out.trim();
}


// The Fullsend dashboard fetches its data after load; wait for its "Updated …" stamp.
export async function fullsendReady(page) {
  await page.waitForFunction(() => /^Updated/.test(document.getElementById('updated')?.textContent || ''), null, { timeout: 30000 }).catch(() => {});
  await sleep(600);
}

// Sign in to the GitHub emulator (off camera: call before clip()).
export async function githubLogin(r) {
  await r.page.goto(`${URL('github')}/ui/login`, { waitUntil: 'networkidle' });
  // Already signed in (same browser, earlier chapter): the login page has no form.
  if (!(await r.page.waitForSelector('#username', { timeout: 4000 }).catch(() => null))) return;
  await r.page.fill('#username', 'admin');
  await r.page.fill('#password', await githubAdminPassword());
  await Promise.all([r.page.waitForURL(u => !u.pathname.endsWith('/login'), { timeout: 15000 }).catch(() => {}), r.page.press('#password', 'Enter')]);
  await sleep(1000);
}

// Sign in to the relay console: a password input, so only dots reach a frame.
export async function relayLogin(r) {
  const key = await relayAdminKey();
  await r.cut(async () => {
    await r.page.fill('#admin-key', key);
    await r.page.press('#admin-key', 'Enter');
    await r.page.waitForSelector('button[data-view="projects"]', { state: 'visible', timeout: 15000 }).catch(() => {});
    await sleep(800);
  });
}

// --- the recorder --------------------------------------------------------------------------
export async function recorder(outRoot) {
  const ROOT = path.resolve(outRoot);
  fs.mkdirSync(ROOT, { recursive: true });
  const logFile = path.join(ROOT, 'events.log');
  const log = (...a) => { const line = `${new Date().toISOString()} ${a.join(' ')}`; console.log(line); fs.appendFileSync(logFile, line + '\n'); };

  const browser = await chromium.launch({ executablePath: process.env.CHROME || '/usr/bin/google-chrome', args: ['--force-device-scale-factor=1.3333333'] });
  const ctx = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 810 }, deviceScaleFactor: 4 / 3 });
  const page = await ctx.newPage();
  const cdp = await ctx.newCDPSession(page);

  const state = { step: '', title: '', sub: '', term: [], ff: 0, since: 0, tag: '' };
  let cur = null;   // the clip being recorded

  function addFrame(jpg, ts) {
    if (!cur.n) { const [w, h] = jpegSize(jpg); log('frame size', `${w}x${h}`); if (w < 1920) log('WARNING: frames are smaller than 1920 wide and will be upscaled'); }
    const name = `frames/${String(cur.n++).padStart(6, '0')}.jpg`;
    fs.writeFileSync(path.join(cur.dir, name), jpg);
    fs.writeSync(cur.index, `${ts} ${name}\n`);
  }
  cdp.on('Page.screencastFrame', async f => {
    cdp.send('Page.screencastFrameAck', { sessionId: f.sessionId }).catch(() => {});
    // During a cut, and for frames captured before it ended, nothing is kept.
    if (!cur || cur.paused || f.metadata.timestamp < cur.resumedAt) return;
    addFrame(Buffer.from(f.data, 'base64'), f.metadata.timestamp);
  });

  // Overlays: caption bar (bottom), terminal card (top right), FF badge, illustration tag.
  function overlay(s) {
    // Overlays are manual popovers, so they share the browser's top layer with modal
    // dialogs; re-showing them at each draw keeps them above any dialog the page opens.
    const reset = { margin: '0', border: '0', inset: 'auto', width: 'auto', height: 'auto', overflow: 'visible', color: 'inherit' };
    const mk = (id, css) => { let e = document.getElementById(id); if (!e) { e = document.createElement('div'); e.id = id; e.popover = 'manual'; document.documentElement.appendChild(e); } Object.assign(e.style, reset, css); return e; };
    const raise = e => { if (e.style.display === 'none') { try { e.hidePopover(); } catch {} return; } try { e.hidePopover(); } catch {} try { e.showPopover(); } catch {} };
    const cap = mk('__cap', { position: 'fixed', left: '0', right: '0', bottom: '0', zIndex: 2147483647, background: 'rgba(14,17,24,.93)', color: '#f4f6fa', font: '15px/1.4 system-ui,sans-serif', padding: '11px 22px', pointerEvents: 'none', display: s.title ? 'flex' : 'none', alignItems: 'center', gap: '18px', boxShadow: '0 -2px 12px rgba(0,0,0,.25)' });
    cap.replaceChildren();
    const step = document.createElement('div'); step.textContent = s.step; Object.assign(step.style, { font: '700 12px system-ui', letterSpacing: '.07em', textTransform: 'uppercase', color: '#8fb0ff', whiteSpace: 'nowrap' });
    const body = document.createElement('div'); body.style.flex = '1';
    const title = document.createElement('div'); title.textContent = s.title; title.style.font = '600 18px/1.3 system-ui,sans-serif';
    body.append(title);
    if (s.sub) { const sub = document.createElement('div'); sub.textContent = s.sub; sub.style.color = '#b9c0cc'; body.append(sub); }
    cap.append(step, body);
    clearInterval(window.__capTick);
    if (s.ff) {
      const b = document.createElement('div'); Object.assign(b.style, { font: '700 15px ui-monospace,monospace', background: '#f0bf6a', color: '#1d1f23', padding: '6px 10px', borderRadius: '6px', whiteSpace: 'nowrap' });
      const tick = () => { const e = Math.max(0, Math.floor(Date.now() / 1000 - s.since)); b.textContent = `⏩ ${s.ff}×  ${String(Math.floor(e / 60)).padStart(2, '0')}:${String(e % 60).padStart(2, '0')}`; };
      tick(); window.__capTick = setInterval(tick, 250); cap.append(b);
    }
    const term = mk('__term', { position: 'fixed', top: '14px', right: '14px', zIndex: 2147483647, maxWidth: '660px', background: 'rgba(20,22,28,.95)', color: '#d7f7d0', font: '13px/1.45 ui-monospace,monospace', padding: '10px 14px', borderRadius: '8px', pointerEvents: 'none', whiteSpace: 'pre-wrap', boxShadow: '0 6px 24px rgba(0,0,0,.35)' });
    term.textContent = s.term.join('\n'); term.style.display = s.term.length ? 'block' : 'none';
    const tag = mk('__tag', { position: 'fixed', top: '14px', left: '14px', zIndex: 2147483647, font: '700 12px system-ui', letterSpacing: '.07em', textTransform: 'uppercase', background: '#f0bf6a', color: '#1d1f23', padding: '5px 9px', borderRadius: '5px', pointerEvents: 'none' });
    tag.textContent = s.tag; tag.style.display = s.tag ? 'block' : 'none';
    [cap, term, tag].forEach(raise);
  }
  const draw = () => page.evaluate(overlay, state).catch(() => {});
  page.on('load', draw);
  page.on('domcontentloaded', draw);

  const r = {
    page, ctx, log, state, draw,
    async clip(name) {
      const dir = path.join(ROOT, name);
      fs.rmSync(dir, { recursive: true, force: true });
      fs.mkdirSync(path.join(dir, 'frames'), { recursive: true });
      cur = { name, dir, n: 0, index: fs.openSync(path.join(dir, 'frames.txt'), 'a'), segments: [[Date.now() / 1000, 1]], speed: 1, paused: false, resumedAt: 0 };
      Object.assign(state, { step: '', title: '', sub: '', term: [], ff: 0, tag: '' });
      await draw();
      await cdp.send('Page.startScreencast', { format: 'jpeg', quality: 95, maxWidth: 1920, maxHeight: 1080 });
      log('clip start', name);
    },
    speed(x) { cur.speed = x; cur.segments.push([Date.now() / 1000, x]); state.ff = x > 1 ? x : 0; if (x > 1) state.since = Date.now() / 1000; log('speed', x); return draw(); },
    caption(step, title, sub = '') { Object.assign(state, { step, title, sub }); log('caption', step, '|', title); return draw(); },
    tag(text) { state.tag = text; return draw(); },
    term(lines) { state.term = lines.map(redact); return draw(); },
    // A cut: while fn() changes the page (navigation, rendering), frames are dropped and the
    // time is squeezed out of the video; the finished scene is then captured in one
    // full-resolution snapshot. No half-loaded page or raw diagram source reaches a frame.
    async cut(fn) {
      if (!cur || cur.paused) { await fn(); await draw(); return; }
      const before = cur.speed;
      cur.segments.push([Date.now() / 1000, 1e6]);
      cur.paused = true;
      try { await fn(); await draw(); await sleep(250); }
      finally {
        const shot = await cdp.send('Page.captureScreenshot', { format: 'jpeg', quality: 95 }).catch(() => null);
        const t = Date.now() / 1000;
        if (shot) addFrame(Buffer.from(shot.data, 'base64'), t);
        cur.segments.push([t, before]);
        cur.resumedAt = t;
        cur.paused = false;
      }
    },
    // Caption, tag and page change together, at one cut.
    scene({ step, title, sub = '', tag = '' }, fn) {
      return r.cut(async () => { Object.assign(state, { step, title, sub, tag }); log('caption', step, '|', title); await fn?.(); });
    },
    go(url) { return r.cut(async () => { log('goto', url); await page.goto(url, { waitUntil: 'networkidle', timeout: 30000 }).catch(e => log('goto error', e.message.split('\n')[0])); await sleep(400); }); },
    async scroll(px, steps = 14, pause = 120) { for (let i = 0; i < steps; i++) { await page.mouse.wheel(0, px / steps); await sleep(pause); } },
    async hold(ms) { await sleep(ms); },
    // Scrolls so the first occurrence of `text` sits a third of the way down the screen.
    async scrollToText(text) {
      return page.evaluate(t => {
        const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        for (let n = w.nextNode(); n; n = w.nextNode()) {
          const i = n.textContent.indexOf(t);
          if (i < 0) continue;
          const range = document.createRange(); range.setStart(n, i); range.setEnd(n, i + t.length);
          window.scrollTo(0, range.getBoundingClientRect().top + window.scrollY - innerHeight / 3);
          return true;
        }
        return false;
      }, text).catch(() => false);
    },
    // Runs a real command and streams its output into the terminal card (redacted).
    // `header` lines are shown first (e.g. "$ command"); `input` is written to stdin.
    runCard(cmd, { header = [], input, keep = 12, cwd } = {}) {
      return new Promise(resolve => {
        const shown = [...header];
        r.term(shown);
        const p = spawn('bash', ['-lc', cmd], { cwd });
        let out = '', buf = '';
        const feed = d => { out += d; buf += d; let i; while ((i = buf.indexOf('\n')) >= 0) { const l = buf.slice(0, i); buf = buf.slice(i + 1); log('card>', redact(l).slice(0, 200)); if (l.trim()) { shown.push(l.slice(0, 96)); while (shown.length > keep) shown.splice(header.length ? 1 : 0, 1); r.term(shown); } } };
        p.stdout.on('data', feed); p.stderr.on('data', feed);
        if (input !== undefined) { p.stdin.write(input); }
        p.stdin.end();
        p.on('close', code => { if (buf.trim()) { shown.push(buf.slice(0, 96)); r.term(shown); } log('card exit', code); resolve({ code, out }); });
      });
    },
    // A full-frame page drawn locally: title slides, terminals, diagrams.
    html(body, css = '') {
      // Start from about:blank: setContent keeps the current document's origin and CSP, and
      // some consoles (Model Relay's) forbid inline styles, which left these pages unstyled.
      return r.cut(async () => { await page.goto('about:blank'); await page.setContent(`<!doctype html><html><head><meta charset="utf-8"><style>
        html,body{margin:0;height:100%;background:#11141b;color:#eef1f6;font-family:system-ui,sans-serif}${css}</style></head><body>${body}</body></html>`); });
    },
    async slide(kicker, heading, text) {
      await r.html(`<div style="height:100vh;display:grid;place-items:center"><div style="max-width:980px;padding:40px">
        <div style="color:#8fb0ff;font-weight:700;letter-spacing:.08em;text-transform:uppercase;font-size:14px">${kicker}</div>
        <h1 style="font-size:50px;line-height:1.12;margin:14px 0 20px">${heading}</h1>
        <p style="font-size:21px;line-height:1.55;color:#b9c0cc;margin:0">${text}</p></div></div>`);
    },
    // Runs real commands and shows their (redacted) output as a terminal, line by line.
    async terminal(title, commands, { lineDelay = 25, holdMs = 2500 } = {}) {
      const esc = s => s.replace(/[&<>]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' }[c]));
      await r.html(`<div style="padding:28px 34px"><div style="color:#8a93a3;font:600 13px system-ui;letter-spacing:.06em;text-transform:uppercase;margin-bottom:12px">${esc(title)}</div><pre id="t" style="margin:0;font:15px/1.5 ui-monospace,'DejaVu Sans Mono',monospace;color:#d7f7d0;white-space:pre"></pre></div>`);
      for (const c of commands) {
        const shown = c.show || c.cmd;
        const res = await sh(c.cmd);
        log('terminal', shown, 'exit', res.code);
        const lines = [`$ ${shown}`, ...redact(res.out).replace(/\s+$/, '').split('\n').slice(0, c.maxLines || 40)];
        for (const l of lines) { await page.evaluate(([l]) => { const t = document.getElementById('t'); t.textContent += l + '\n'; window.scrollTo(0, document.body.scrollHeight); }, [l]); await sleep(lineDelay); }
        await page.evaluate(() => { document.getElementById('t').textContent += '\n'; });
        await sleep(c.holdMs ?? holdMs);
      }
    },
    mermaid(source, { label = '' } = {}) {
      return r.cut(async () => {
      // Mermaid sizes the SVG to its natural width; the box below makes it fill the frame
      // (aspect ratio kept by the SVG's viewBox), leaving room for the caption bar.
      await r.html(`<div style="height:100vh;display:flex;flex-direction:column;align-items:center;padding:56px 48px 96px;box-sizing:border-box">
        ${label ? `<div style="color:#8fb0ff;font:700 15px system-ui;letter-spacing:.08em;text-transform:uppercase;margin-bottom:16px">${label}</div>` : ''}
        <div id="box" style="flex:1;width:100%;min-height:0"><pre class="mermaid" style="margin:0;height:100%">${source.replace(/</g, '&lt;')}</pre></div></div>`,
        `.mermaid svg{width:100%!important;height:100%!important;max-width:none!important}`);
      await page.addScriptTag({ path: MERMAID_JS });
      await page.evaluate(async () => {
        mermaid.initialize({ startOnLoad: false, theme: 'base', fontFamily: 'Noto Sans, sans-serif', flowchart: { curve: 'basis', padding: 14, htmlLabels: false, wrappingWidth: 420 },
          themeVariables: { background: '#11141b', primaryColor: '#1f2633', primaryTextColor: '#eef1f6', primaryBorderColor: '#6f8fd8',
            lineColor: '#9aa5b8', secondaryColor: '#1f2633', tertiaryColor: '#161b24', clusterBkg: '#161b24', clusterBorder: '#3d4a63',
            edgeLabelBackground: '#11141b', titleColor: '#8fb0ff', fontSize: '16px', fontFamily: 'Noto Sans, sans-serif',
            noteBkgColor: '#26304a', noteTextColor: '#eef1f6', noteBorderColor: '#6f8fd8', actorBkg: '#1f2633', actorTextColor: '#eef1f6', signalTextColor: '#eef1f6' } });
        await mermaid.run();
      });
      });
    },
    async done() {
      const c = cur;
      await cdp.send('Page.stopScreencast').catch(() => {});
      await sleep(300);
      cur = null;
      c.end = Date.now() / 1000;
      fs.closeSync(c.index);
      const out = await encode(c, log);
      log('clip done', c.name, out);
      return out;
    },
    async close() { await browser.close(); },
  };
  return r;
}

// Each frame lasts until the next one, divided by the speed in force; a static page sends
// no new frames, so long holds are one frame with a long duration.
export async function encode(c, log = console.log) {
  const lines = fs.readFileSync(path.join(c.dir, 'frames.txt'), 'utf8').trim().split('\n').filter(Boolean)
    .map(l => l.split(' ')).map(([t, f]) => [Number(t), f]);
  if (!lines.length) { log('no frames for', c.name); return null; }
  const end = c.end ?? Date.now() / 1000;
  const seg = c.segments;
  const vt = t => { let v = 0; for (let i = 0; i < seg.length; i++) { const [s, x] = seg[i]; const e = seg[i + 1]?.[0] ?? Infinity; if (t <= s) break; v += (Math.min(t, e) - s) / x; } return v; };
  let list = '';
  for (let i = 0; i < lines.length; i++) {
    const [t, f] = lines[i];
    const next = i + 1 < lines.length ? lines[i + 1][0] : end;
    list += `file '${f}'\nduration ${Math.max(vt(next) - vt(t), 0.001).toFixed(4)}\n`;
  }
  // The concat demuxer needs the last file repeated, and ffmpeg then stretches the final
  // frame by the previous gap, so the output is cut to the computed length with -t.
  list += `file '${lines.at(-1)[1]}'\n`;
  const total = vt(end) - vt(lines[0][0]);
  fs.writeFileSync(path.join(c.dir, 'concat.txt'), list);
  fs.writeFileSync(path.join(c.dir, 'segments.json'), JSON.stringify({ segments: seg, end }));
  const out = path.join(c.dir, '..', `${c.name}.mp4`);
  await new Promise(res => spawn(FFMPEG, ['-loglevel', 'error', '-y', '-f', 'concat', '-safe', '0', '-i', 'concat.txt', '-t', total.toFixed(3),
    '-vf', 'fps=30,scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,format=yuv420p',
    '-c:v', 'libx264', '-preset', 'slow', '-crf', '16', '-movflags', '+faststart', out], { cwd: c.dir, stdio: 'inherit' }).on('close', res));
  return out;
}
