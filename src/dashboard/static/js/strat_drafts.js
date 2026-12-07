(() => {
  const form = document.getElementById('strat-draft-form');
  const fields = ['a', 'b'].map(arm => document.getElementById('strat-draft-' + arm));
  const status = document.getElementById('strat-draft-status');
  const preview = document.getElementById('strat-draft-preview');
  const run = document.getElementById('strat-draft-run');
  const profile = document.getElementById('strat-draft-profile');
  const customPanel = document.getElementById('draft-custom-panel');
  const suitePanel = document.getElementById('draft-suite-panel');
  const task = document.getElementById('draft-case-task');
  const criteria = document.getElementById('draft-case-criteria');
  const evidence = document.getElementById('draft-evidence');
  const mode = () => form.querySelector('input[name="draft-case-mode"]:checked')?.value || "custom";
  const change = document.getElementById('strat-draft-change');
  const excerpts = ['a', 'b'].map(arm => document.getElementById('strat-draft-diff-' + arm));

  function showChange(base, candidate) {
    const a = base.split('\n');
    const b = candidate.split('\n');
    let start = 0;
    while (start < Math.min(a.length, b.length) && a[start] === b[start]) start++;
    let endA = a.length;
    let endB = b.length;
    while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) {
      endA--;
      endB--;
    }
    change.textContent = `First difference at line ${start + 1} · A: ${endA - start} lines in the changed span · B: ${endB - start}`;
    excerpts[0].textContent = a.slice(start, endA).join('\n') || '(No text on this side)';
    excerpts[1].textContent = b.slice(start, endB).join('\n') || '(No text on this side)';
  }

  let drafts, selected, custom;
  const invalidate = event => {
    if (event.target.matches?.("[data-case-filter]")) return;
    drafts = undefined;
    status.textContent = '';
    preview.hidden = true;
  };
  form.addEventListener('input', invalidate);
  form.addEventListener('change', event => {
    if (event.target.name === 'draft-case-mode') {
      customPanel.hidden = mode() !== 'custom';
      suitePanel.hidden = mode() !== 'suite';
    }
    invalidate(event);
  });
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const [base, candidate] = fields.map(field => field.value);
    preview.hidden = true;
    if (!base.trim() || !candidate.trim() || base === candidate) {
      status.textContent = 'Enter two different, non-empty drafts.';
      return;
    }
    if ([base, candidate].some(text => new TextEncoder().encode(text).length > 64000)) {
      status.textContent = 'Each draft must be at most 64,000 UTF-8 bytes.';
      return;
    }
    selected = [];
    custom = null;
    if (mode() === 'custom') {
      if (!task.value.trim()) {
        status.textContent = 'Enter a task or input for the custom case.';
        task.focus();
        return;
      }
      const encoder = new TextEncoder();
      if (encoder.encode(task.value).length > 32000 || encoder.encode(criteria.value).length > 8000) {
        status.textContent = 'The custom input or criteria exceeds the UTF-8 size limit.';
        return;
      }
      custom = {task: task.value, criteria: criteria.value};
      evidence.textContent = '1 custom case per version. Results apply only to this scenario.' +
        (criteria.value.trim() ? ' The judge will also score your criteria.' : ' The judge will score how well each answer completes the task.');
    } else {
      selected = [...form.querySelectorAll('input[name="case"]:checked')].map(input => input.value);
      if (profile && !selected.length) {
        status.textContent = 'Select at least one case.';
        return;
      }
      evidence.textContent = `${selected.length} per version · ${selected.length * 2} case executions before judging.`;
    }
    drafts = {base, candidate};
    showChange(base, candidate);
    status.textContent = 'Preview ready. No drafts were sent or scored.';
    preview.hidden = false;
  });
  run?.addEventListener('click', async () => {
    const count = custom ? 1 : selected?.length;
    if (!drafts || !window.confirm(`Run ${count} ${count === 1 ? 'case' : 'cases'} on each draft (${count * 2} total), plus paid judging?`)) return;
    run.disabled = true;
    try {
      const response = await fetch('/api/evals/strat/drafts?' + new URLSearchParams({profile: form.dataset.profile}), {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({drafts, ...(custom ? {custom_case: custom} : {cases: selected}),
                              profile: JSON.parse(profile.textContent)}),
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      window.location.assign('/evals/strat/' + encodeURIComponent(data.id));
    } catch (error) {
      status.textContent = error.message;
      run.disabled = false;
    }
  });
})();
