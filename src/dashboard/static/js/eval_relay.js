(() => {
  const container = document.getElementById('eval-relay-usage');
  const rows = document.getElementById('eval-relay-rows');
  const status = document.getElementById('eval-relay-status');
  const progress = document.getElementById('eval-progress-feed');
  const number = new Intl.NumberFormat();
  const armNames = {base: 'A · Baseline', candidate: 'B · Candidate'};

  async function refresh() {
    try {
      const response = await fetch(container.dataset.url, {cache: 'no-store'});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (data.status === 'available') {
        rows.replaceChildren();
        let partial = false;
        for (const [arm, phases] of Object.entries(data.arms)) {
          for (const [role, usage] of Object.entries(phases)) {
            partial ||= usage.partial;
            const row = document.createElement('tr');
            row.className = 'border-t dark:border-slate-700';
            const tokens = ['input_tokens', 'output_tokens', 'cache_read_input_tokens',
              'cache_creation_input_tokens'].map(key => usage.tokens ? number.format(usage.tokens[key]) : '—');
            const requests = `${usage.measured}/${usage.requests} measured` +
              (usage.failed ? ` · ${usage.failed} failed` : '');
            const model = (usage.models.join(', ') || '—') +
              (usage.upstreams.length ? ` (${usage.upstreams.join(', ')})` : '');
            for (const value of [armNames[arm], role, requests, ...tokens, model]) {
              const cell = document.createElement('td');
              cell.className = 'pr-3 py-1';
              cell.textContent = value;
              row.append(cell);
            }
            rows.append(row);
          }
        }
        status.textContent = partial ? 'Partial usage. Some requests have missing measurements.' :
          'Usage measured by Model Relay for tagged requests.';
        container.hidden = false;
      } else {
        status.textContent = {
          untagged: 'This run predates Relay request tagging. Its usage cannot be attributed exactly.',
          waiting: 'No tagged model requests recorded yet.',
          unavailable: 'Model Relay telemetry is unavailable.',
        }[data.status] || 'Model Relay telemetry is unavailable.';
      }
    } catch {
      status.textContent = 'Model Relay telemetry is unavailable.';
    }
    if (progress.dataset.terminal !== 'true') window.setTimeout(refresh, 10000);
  }

  refresh();
})();
