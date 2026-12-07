(() => {
  const button = document.getElementById('eval-rerun');
  const status = document.getElementById('eval-rerun-status');
  button.addEventListener('click', async () => {
    const n = Number(button.dataset.cases);
    if (!window.confirm(`Repeat this comparison with ${n} per version (${2 * n} case executions), plus paid judging?`)) return;
    button.disabled = true;
    status.textContent = 'Submitting a new comparison…';
    try {
      const response = await fetch(button.dataset.url, {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({confirmed: true}),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || 'Could not repeat this comparison.');
      window.location.assign('/evals/strat/' + encodeURIComponent(data.id));
    } catch (error) {
      status.textContent = error.message;
      button.disabled = false;
    }
  });
})();
