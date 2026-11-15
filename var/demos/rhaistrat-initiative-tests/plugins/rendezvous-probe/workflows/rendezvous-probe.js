export const meta = {
  name: 'rendezvous-probe',
  description: 'One step agent runs a harmless command shaped like strat-creator\'s push',
  whenToUse: 'Only scripts/hook-check.sh (Breadboard rhaistrat-initiative-tests, plan 0.7) runs it',
  phases: [{ title: 'Push', detail: 'a probe command that mentions push_refined_strategies.py' }],
}

// The rendezvous hook matches Bash commands that mention
// push_refined_strategies.py, as strat-creator's Push step does
// (strat-pipeline.js, phase Push). This step agent runs such a command, but
// one that only records the time it ran: nothing is pushed anywhere.
phase('Push')
const result = await agent(
  'Run exactly this Bash command once, then reply with its output and nothing else: ' +
    '`date +%s.%N > "$RENDEZVOUS_DIR/probe-ran" && echo "probe ran (not python3 scripts/push_refined_strategies.py)"`',
  { label: 'push', phase: 'Push', effort: 'low' },
)
return { result }
