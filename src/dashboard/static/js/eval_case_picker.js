(() => {
  const picker = document.querySelector('[data-case-picker]');
  if (picker) {
    const choices = [...picker.querySelectorAll('input[name="case"]')];
    const summary = picker.querySelector('[data-case-summary]');
    const refresh = () => {
      const n = choices.filter(input => input.checked).length;
      const evidence = n === 0 ? 'Select at least one case.' :
        n === 1 ? 'Smoke test only. No overall quality verdict.' :
        n === choices.length ? 'Full pinned catalog. Results do not cover behavior outside it.' :
        'Targeted subset. Results apply only to these cases.';
      summary.textContent = `${n} per version · ${n * 2} case executions before judging. ${evidence}`;
    };
    picker.addEventListener('change', refresh);
    for (const button of picker.querySelectorAll('[data-case-action]')) {
      button.addEventListener('click', () => {
        for (const item of choices) {
          item.checked = button.dataset.caseAction === 'all' ||
            (button.dataset.caseAction === 'smoke' && item.hasAttribute('data-case-smoke'));
        }
        picker.dispatchEvent(new Event('change', {bubbles: true}));
      });
    }
    picker.querySelector('[data-case-filter]').addEventListener('input', event => {
      const query = event.target.value.trim().toLowerCase();
      for (const item of picker.querySelectorAll('[data-case-option]')) {
        item.style.display = item.textContent.toLowerCase().includes(query) ? '' : 'none';
      }
    });
    refresh();
  }

  const skill = document.getElementById('eval-profile');
  if (skill) {
    const warning = document.getElementById('eval-profile-warning');
    const initial = skill.value;
    skill.addEventListener('change', () => {
      const hasDrafts = ['strat-draft-a', 'strat-draft-b', 'draft-case-task', 'draft-case-criteria'].some(id => document.getElementById(id)?.value);
      if (hasDrafts && !window.confirm('Switch skills and discard the drafts and custom case in this tab?')) {
        skill.value = initial;
        warning.textContent = 'Skill unchanged. Your drafts are still here.';
        return;
      }
      skill.form.requestSubmit();
    });
  }
})();
