(() => {
  const feed = document.getElementById('eval-progress-feed');
  const caption = document.getElementById('eval-progress-caption');
  const heading = document.getElementById('eval-stage-heading');
  const wasTerminal = feed.dataset.terminal === 'true';
  const stageLabels = {
    queued: 'Queued',
    'running base': 'Running A · Baseline',
    'running candidate': 'Running B · Candidate',
  };

  async function refresh() {
    try {
      const response = await fetch(feed.dataset.url, {cache: 'no-store'});
      if (!response.ok) throw new Error('Progress could not be loaded.');
      const {terminal, stage, events} = await response.json();
      const follow = feed.scrollHeight - feed.scrollTop - feed.clientHeight < 24;
      const lines = events.map(({at, message}) => at ?
        `${new Date(at).toLocaleTimeString()}  ${message}` : message).join('\n');
      if (feed.textContent !== lines) {
        feed.textContent = lines;
        if (follow) feed.scrollTop = feed.scrollHeight;
      }
      caption.textContent = terminal ? 'Job ended.' : 'Updating automatically. New entries appear as the job moves stages.';
      if (!terminal && stageLabels[stage] && heading.textContent !== stageLabels[stage]) {
        heading.textContent = stageLabels[stage];
      }
      if (terminal && !wasTerminal) {
        window.location.reload();
      } else if (!terminal) {
        window.setTimeout(refresh, 3500);
      }
    } catch {
      caption.textContent = 'Could not load progress. Retrying…';
      window.setTimeout(refresh, 6500);
    }
  }
  refresh();
})();
