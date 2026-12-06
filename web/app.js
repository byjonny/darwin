'use strict';
const $ = id => document.getElementById(id);
const stages = ['Write', 'Check', 'Attack', 'Practice', 'Learn', 'Again'];
const state = {data: null, run: 0, gen: 0, tick: 0, timer: null, view: 'loop', role: 'proposer', task: 0};
const pad = n => String(n).padStart(2, '0');
const pct = n => `${Math.round(n * 100)}%`;
const escapeHTML = value => String(value).replace(/[&<>"']/g, char => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[char]));
const current = () => state.data.runs[state.run].generations[state.gen];
const step = () => Math.floor(state.tick / 6);
const metric = () => current().metrics[step()];
const example = () => current().examples[step()];
const isAttack = () => state.data.runs[state.run].attack;
function stop() {
  clearInterval(state.timer);
  state.timer = null;
  $('play').innerHTML = '<span>▶</span> Play loop';
}
function selectGeneration(index) {
  stop(); state.gen = index; state.tick = 0; state.task = 0; render();
}
function eventFor(role) {
  const width = isAttack() ? 3 : 2;
  return current().events.slice(step() * width, (step() + 1) * width).find(event => event.role === role);
}
function fact(value, label) { return `<div class="fact">${escapeHTML(value)}<small>${escapeHTML(label)}</small></div>`; }
function renderInspector() {
  const stage = state.tick % 6;
  const m = metric();
  const e = example();
  const attack = isAttack();
  const details = [
    {role: 'PROPOSER INSTANCE', title: 'Write a better challenge.', description: 'The proposer invents a task, its reference solution, and example inputs. Prior tasks provide context for the next challenge.', facts: [fact(m.proposals, 'proposals'), fact(m.valid_tasks, 'valid tasks')], label: 'GENERATED REFERENCE', code: e.proposal.code, insight: 'The policy is scripted in this replay. The task and sandbox results come from an actual CPU run.'},
    {role: 'EXECUTION SANDBOX', title: 'Trust execution, not intuition.', description: 'The reference runs in an isolated subprocess. Invalid proposals, crashes, non-deterministic outputs, and trivial tasks are filtered out.', facts: [fact(pct(m.valid_task_rate), 'valid proposals'), fact(e.original_asserts.length, 'original tests / task')], label: 'VERIFIED ASSERTIONS', code: e.original_asserts.join('\n'), insight: 'Assertions are generated from executed reference outputs. No human labels or benchmark answers are needed.'},
    {role: attack ? 'ATTACKER INSTANCE' : 'ATTACK DISABLED', title: attack ? 'Find the blind spots.' : 'What happens without attack?', description: attack ? 'A fresh context of the same policy proposes edge cases. Only inputs that execute against the reference become hidden tests.' : 'This separate CPU run disables the attacker. Shortcut solutions pass the original tests, eliminating the useful difficulty signal.', facts: [fact(m.attack_inputs_verified, 'verified inputs'), fact(m.attack_caught_solvers, 'shortcuts caught')], label: attack ? 'VERIFIED HIDDEN TESTS' : 'BASELINE RESULT', code: attack ? e.attack_asserts.join('\n') : `original_pass_rate = ${m.solver_orig_pass_rate}\nfull_pass_rate = ${m.solver_pass_rate}\nlearnable_tasks = ${m.learnable_tasks}`, insight: attack ? 'Negative inputs expose the shortcut: summing clamped numbers without first ignoring negatives.' : 'Switch “With attack” back on to see adversarial verification reveal the buggy solvers.'},
    {role: 'SOLVER INSTANCE', title: 'Solve. Execute. Improve.', description: 'The solver sees the task and just one original assertion. Each candidate is graded on all original and hidden attack tests.', facts: [fact(pct(m.solver_orig_pass_rate), 'original pass rate'), fact(pct(m.solver_pass_rate), 'full pass rate')], label: 'SHORTCUT SOLUTION', code: e.solutions[1].code + `\n\n# Original tests: ${e.solutions[1].orig_passed ? 'PASS' : 'FAIL'}\n# Attack tests: ${attack ? (e.solutions[1].attack_passed ? 'PASS' : 'FAIL') : 'disabled'}`, insight: attack ? 'Half of the scripted candidates forget to ignore negatives. They pass the initial tests but fail the adversarial ones.' : 'With no hidden attack tests, this incorrect shortcut receives the same passing reward as the correct solution.'},
    {role: 'JOINT GRPO UPDATE', title: 'Three signals. One update.', description: 'The training architecture combines rewards from all three roles. Group-normalized advantages update a single shared LoRA policy.', facts: [fact(m.n_updates, 'nonzero-advantage samples'), fact(m.learnable_tasks, 'learnable tasks')], label: 'RECORDED REWARD SIGNALS', code: `solver_pass_rate = ${m.solver_pass_rate}\nproposer_reward_mean = ${m.prop_reward_mean}\nattacker_reward_mean = ${m.attack_reward_mean}\nclip_eps_high = 0.28`, insight: 'No weights are trained here. DryRunBackend records the update call; loss and KL are mock zeros, not learning progress.'},
    {role: 'GENERATION HANDOFF', title: 'The end is a beginning.', description: 'Tasks with intermediate solve rates enter the buffer. A generation’s checkpoint and task buffer seed the next generation.', facts: [fact(m.learnable_tasks, 'new learnable tasks'), fact(m.buffer_size, 'buffer size')], label: 'CHECKPOINT LINEAGE', code: `generation = ${state.gen + 1}\nparent = ${current().parent || 'base policy'}\ncheckpoint = ${current().checkpoint}\nbuffer_size = ${m.buffer_size}`, insight: 'In this CPU demo the checkpoint is a dry-run marker, not trained model weights. The generation and buffer handoffs are real.'}
  ];
  const d = details[stage];
  $('detail-role').textContent = d.role;
  $('detail-title').textContent = d.title;
  $('detail-description').textContent = d.description;
  $('detail-facts').innerHTML = d.facts.join('');
  $('code-label').textContent = d.label;
  $('detail-code').textContent = d.code;
  $('detail-insight').textContent = d.insight;
  $('inspector-index').textContent = `${pad(stage + 1)} — 06`;
}
function renderInstances() {
  const definitions = [
    ['proposer', '✳', 'Proposer', 'Invents a self-contained exercise and reference implementation from the task buffer.', 'Task buffer → new challenge'],
    ['attacker', 'ϟ', 'Attacker', 'Looks for edge-case inputs that expose shortcuts. Cannot see the reference implementation.', 'Task + signature → hidden tests'],
    ['solver', '⌘', 'Solver', 'Attempts the challenge using only the description and a single visible example assertion.', 'Task + one example → solution']
  ];
  $('instance-cards').innerHTML = definitions.map(([role, icon, name, description, flow]) => {
    const event = eventFor(role);
    const outputs = event ? event.outputs.reduce((sum, group) => sum + group.length, 0) : 0;
    return `<button class="panel instance-card ${state.role === role ? 'selected' : ''}" data-role="${role}" aria-pressed="${state.role === role}"><span class="instance-icon">${icon}</span><span class="micro-label">SAME POLICY · FRESH CONTEXT</span><h3>${name}</h3><p>${description}</p><span class="micro-label">${outputs} COMPLETIONS THIS STEP</span><div class="instance-footer">${flow} ↗</div></button>`;
  }).join('');
  $('instance-cards').querySelectorAll('button').forEach(button => button.onclick = () => {state.role = button.dataset.role; renderInstances();});
  const selected = eventFor(state.role);
  $('prompt-role').textContent = state.role.toUpperCase();
  $('prompt-text').textContent = selected ? selected.prompts[0].map(message => `[${message.role}]\n${message.content}`).join('\n\n') : 'Attacker disabled in this baseline run. Select “With attack” to inspect the attacker context.';
}
function renderBuffer() {
  const tasks = current().tasks.filter(task => task.step <= step() + 1);
  $('task-count').textContent = `${tasks.length} NEW TASKS`;
  state.task = Math.min(state.task, Math.max(0, tasks.length - 1));
  if (!tasks.length) {
    $('task-list').innerHTML = '<div class="empty-state">No new learnable tasks in this run.<br>Without attack, all solvers pass, so tasks are not added to the learnable buffer.</div>';
    $('task-detail').innerHTML = '<div class="empty-state">The buffer only keeps tasks with 0 &lt; solve rate &lt; 1. Switch on attack to see the curriculum emerge.</div>';
    return;
  }
  $('task-list').innerHTML = tasks.map((task, index) => `<button class="task-row ${index === state.task ? 'selected' : ''}" data-task="${index}" aria-pressed="${index === state.task}"><strong>${pad(index + 1)} &nbsp; ${escapeHTML(task.code.match(/def\s+(\w+)/)?.[1] || 'Generated task')}</strong><small>STEP ${pad(task.step)} · ${pct(task.solve_rate)} SOLVE RATE · ${task.attack_inputs.length} ATTACK INPUTS</small></button>`).join('');
  $('task-list').querySelectorAll('button').forEach(button => button.onclick = () => {state.task = Number(button.dataset.task); renderBuffer();});
  const task = tasks[state.task];
  $('task-detail').innerHTML = `<h3>A challenge worth learning.</h3><p>${escapeHTML(task.description)}</p><h4>REFERENCE IMPLEMENTATION</h4><pre>${escapeHTML(task.code)}</pre><h4>VERIFIED ATTACK INPUTS</h4><pre>${escapeHTML(task.attack_inputs.join('\n'))}</pre><p>Repeated exercises are expected: this recorded demo uses a deterministic scripted proposer, not a generative model.</p>`;
}
function render() {
  if (!state.data) return;
  const m = metric();
  const index = state.tick % 6;
  $('generation').value = String(state.gen);
  $('attack-on').classList.toggle('selected', isAttack());
  $('attack-off').classList.toggle('selected', !isAttack());
  $('attack-on').setAttribute('aria-pressed', String(isAttack()));
  $('attack-off').setAttribute('aria-pressed', String(!isAttack()));
  $('stat-tasks').textContent = pad(m.valid_tasks);
  $('stat-tasks-note').textContent = `${m.valid_tasks} of ${m.proposals} proposals · reference verified`;
  $('stat-attacks').textContent = pad(m.attack_inputs_verified);
  $('stat-rate').textContent = pct(m.solver_pass_rate);
  $('stat-rate-note').textContent = isAttack() ? 'Original + hidden attack tests' : 'Original tests only · no attack';
  $('stat-buffer').textContent = pad(m.buffer_size);
  $('buffer-count').textContent = m.buffer_size;
  $('core-generation').textContent = `GENERATION ${pad(state.gen + 1)}`;
  $('step-caption').textContent = `STEP ${pad(step() + 1)} / ${pad(current().metrics.length)}`;
  $('timeline').max = current().metrics.length * 6 - 1;
  $('timeline').value = state.tick;
  $('timeline-label').textContent = `Generation ${pad(state.gen + 1)} · Step ${pad(step() + 1)} · ${stages[index]}`;
  $('loop-canvas').classList.toggle('paused', !state.timer);
  document.querySelectorAll('[data-stage]').forEach(button => {
    button.classList.toggle('active', Number(button.dataset.stage) === index);
    button.classList.toggle('skipped', button.dataset.stage === '2' && !isAttack());
    button.setAttribute('aria-pressed', String(Number(button.dataset.stage) === index));
  });
  $('original-label').textContent = pct(m.solver_orig_pass_rate);
  $('original-bar').style.width = pct(m.solver_orig_pass_rate);
  $('attack-label').textContent = pct(m.solver_pass_rate);
  $('full-test-label').textContent = isAttack() ? 'Original + attack tests' : 'Full suite · original tests only';
  $('attack-bar').style.width = pct(m.solver_pass_rate);
  $('chart-note').innerHTML = isAttack() ? `<strong>${m.attack_caught_solvers} shortcut solutions caught.</strong> Attack creates a useful learning signal without human labels.` : 'All original tests pass, but known shortcut solutions still contain bugs. No intermediate-difficulty tasks survive.';
  $('lineage').innerHTML = state.data.runs[state.run].generations.map((gen, i) => `${i ? '<span class="lineage-arrow">→</span>' : ''}<button data-gen="${i}" class="${i === state.gen ? 'selected' : ''}" aria-pressed="${i === state.gen}"><span>GENERATION</span><strong>${pad(gen.generation)}</strong><small>${gen.metrics.at(-1).buffer_size} in buffer</small></button>`).join('');
  $('lineage').querySelectorAll('button').forEach(button => button.onclick = () => selectGeneration(Number(button.dataset.gen)));
  renderInspector(); renderInstances(); renderBuffer();
}
document.querySelectorAll('[data-view]').forEach(button => button.onclick = () => {
  state.view = button.dataset.view;
  document.querySelectorAll('[data-view]').forEach(nav => nav.classList.toggle('active', nav === button));
  document.querySelectorAll('.view-panel').forEach(panel => panel.hidden = panel.id !== `view-${state.view}`);
});
document.querySelectorAll('[data-stage]').forEach(button => button.onclick = () => {
  if (!state.data) return;
  stop(); state.tick = step() * 6 + Number(button.dataset.stage); render();
});
$('generation').onchange = event => selectGeneration(Number(event.target.value));
for (const [id, run] of [['attack-on', 0], ['attack-off', 1]]) $(id).onclick = () => {
  if (!state.data) return;
  stop(); state.run = run; state.task = 0; render();
};
$('timeline').oninput = event => { if (state.data) {stop(); state.tick = Number(event.target.value); render();} };
$('reset').onclick = () => {stop(); state.tick = 0; render();};
$('play').onclick = () => {
  if (!state.data) return;
  if (state.timer) {stop(); render(); return;}
  if (state.gen === state.data.runs[state.run].generations.length - 1 && state.tick === current().metrics.length * 6 - 1) {state.gen = 0; state.tick = 0;}
  state.timer = setInterval(() => {
    if (state.tick < current().metrics.length * 6 - 1) state.tick++;
    else if (state.gen < state.data.runs[state.run].generations.length - 1) {state.gen++; state.tick = 0; state.task = 0;}
    else stop();
    render();
  }, 1600);
  $('play').innerHTML = '<span>Ⅱ</span> Pause loop';
  render();
};
async function init() {
  try {
    const response = await fetch('demo.json');
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.data = await response.json();
    if (state.data.schema_version !== 1 || !state.data.runs?.[0]?.generations?.length) throw new Error('Unsupported replay data');
    $('generation').innerHTML = state.data.runs[0].generations.map((gen, i) => `<option value="${i}">Gen ${pad(gen.generation)}</option>`).join('');
    render();
  } catch (error) {
    $('load-error').hidden = false;
    $('load-error').textContent = `Could not load recorded run data. Refresh to retry. (${error.message})`;
    document.querySelectorAll('.toolbar button,.toolbar select,#timeline').forEach(control => control.disabled = true);
  }
}
init();
