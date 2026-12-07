(() => {
  const form = document.getElementById('strat-preview');
  const input = document.getElementById('strat-pr');
  const preview = document.getElementById('strat-spec');
  const base = document.getElementById('strat-base-link');
  const candidate = document.getElementById('strat-candidate-link');
  const diff = document.getElementById('strat-diff-link');
  const cost = document.getElementById('strat-pr-cost');
  const cases = () => [...form.querySelectorAll('input[name="case"]:checked')].map(input => input.value);
  const profile = JSON.parse(document.getElementById('strat-pr-profile').textContent);
  const message = document.getElementById('strat-message');
  const submit = document.getElementById('strat-submit');
  let spec;
  let generation = 0;

  function clear() {
    generation++;
    spec = undefined;
    submit.hidden = preview.hidden = cost.hidden = true;
    message.textContent = '';
  }
  input.addEventListener('input', clear);
  form.addEventListener('change', clear);
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    clear();
    const attempt = generation;
    const selected = cases();
    if (!selected.length) {
      message.textContent = 'Select at least one case.';
      return;
    }
    message.textContent = 'Resolving PR revisions…';
    try {
      const query = new URLSearchParams({pr: input.value, profile: form.dataset.profile});
      for (const id of selected) query.append('case', id);
      const response = await fetch('/api/evals/strat/preview?' + query);
      const data = await response.json();
      if (attempt !== generation) return;
      if (!response.ok) throw new Error(data.error);
      if (![data.base, data.candidate].every(sha => /^[a-f0-9]{40}$/.test(sha))) {
        throw new Error('The preview did not return valid commit revisions.');
      }
      const {case_catalog, cases: defaults, ...pins} = profile;
      if (Object.entries(pins).some(([key, value]) =>
        JSON.stringify(data[key]) !== JSON.stringify(value)) ||
        (case_catalog && data.catalog_size !== case_catalog.length) ||
        JSON.stringify(data.cases) !== JSON.stringify(selected)) {
        throw new Error('The eval profile changed. Reload this tab and preview again.');
      }
      spec = data;
      const repo = 'https://github.com/' + form.dataset.repository;
      base.textContent = spec.base;
      base.href = repo + '/commit/' + spec.base;
      candidate.textContent = spec.candidate;
      candidate.href = repo + '/commit/' + spec.candidate;
      diff.href = repo + '/compare/' + spec.base + '...' + spec.candidate;
      preview.hidden = submit.hidden = cost.hidden = false;
      message.textContent = `PR preview ready. ${spec.cases.length} per version, ${spec.cases.length * 2} total case executions. Nothing has run.`;
    } catch (error) {
      if (attempt === generation) message.textContent = error.message;
    }
  });
  submit.addEventListener('click', async () => {
    if (!spec || !window.confirm(`Run ${spec.cases.length} cases on each commit (${spec.cases.length * 2} total), plus paid judging?`)) return;
    submit.disabled = true;
    try {
      const response = await fetch('/api/evals/strat?' + new URLSearchParams({profile: form.dataset.profile}), {
        method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(spec),
      });
      const data = await response.json();
      if (data.id) window.location.assign('/evals/strat/' + encodeURIComponent(data.id));
      else throw new Error(data.error || 'Submission failed');
    } catch (error) {
      message.textContent = error.message;
      submit.disabled = false;
    }
  });
})();
