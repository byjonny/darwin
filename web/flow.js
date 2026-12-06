const $ = (id) => document.getElementById(id);
const state = { data: null, outcomes: null, runId: '', stepIndex: 0, stage: 0, taskId: null, timer: null, paused: false, playbackMode: 'flow' };
const run = () => state.data.runs.find((r) => r.id === state.runId);
const metric = () => run().metrics[state.stepIndex];
const task = () => run().tasks.find((t) => t.id === state.taskId);
const runLabel = (r) => state.outcomes.runs[r.id]?.label || r.model.replace('Qwen/', '');
const percent = (n) => `${(n * 100).toFixed(1)}%`;
const count = (n, singular) => `${n} ${singular}${n === 1 ? '' : 's'}`;
const taskName = (t) => (t.code.match(/^\s*(?:async\s+)?def\s+(\w+)/m) || [null, t.description.slice(0, 65)])[1];
function el(tag, className = '', text = '') { const node = document.createElement(tag); node.className = className; node.textContent = text; return node; }
function stageStat(id, full, compact) {
  const short = el('abbr', 'stat-compact', compact); short.title = full;
  $(id).replaceChildren(el('span', 'stat-full', full), short);
}
function note(text) { return el('p', 'detail-note', text); }
function codeBlock(label, code) {
  const wrap = el('div', 'code-section'); wrap.append(el('div', 'code-label', label));
  const pre = el('pre', 'code-block'); pre.tabIndex = 0; pre.append(el('code', '', code)); wrap.append(pre); return wrap;
}
function rawDetails(label, value) {
  const d = el('details', 'raw-details'); d.append(el('summary', '', label));
  const pre = el('pre', 'code-block', typeof value === 'string' ? value : JSON.stringify(value, null, 2)); pre.tabIndex = 0; d.append(pre); return d;
}
function grid(values) {
  const g = el('div', 'data-grid');
  values.forEach(([label, value]) => { const c = el('div', 'data-cell'); c.append(el('span', '', label), el('strong', '', String(value))); g.append(c); });
  return g;
}
function stop(paused = false) {
  clearInterval(state.timer); state.timer = null; state.paused = paused;
  $('play').textContent = paused && state.playbackMode === 'flow' ? '▶ Resume replay' : '▶ Replay flow';
  $('training-play').textContent = paused && state.playbackMode === 'training' ? '▶ Resume training' : '▶ Replay training';
  document.body.classList.remove('replaying');
}
function revealStage() {
  const viewport = document.querySelector('.flow-scroll');
  const active = document.querySelector(state.stage < 0 ? '#predator' : `[data-stage="${state.stage}"]`);
  if (!viewport || !active || viewport.scrollWidth <= viewport.clientWidth) return;
  const frame = viewport.getBoundingClientRect(), card = active.getBoundingClientRect();
  if (card.left >= frame.left && card.right <= frame.right) return;
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  viewport.scrollTo({ left: viewport.scrollLeft + card.left - frame.left - (viewport.clientWidth - card.width) / 2, behavior: reducedMotion ? 'auto' : 'smooth' });
}
function setStage(stage) { state.stage = stage; renderStage(); revealStage(); }
function firstTaskStepIndex(r) {
  const firstTask = r.tasks[0];
  if (!firstTask) return 0;
  const idx = r.metrics.findIndex((m) => m.step === firstTask.step);
  return idx >= 0 ? idx : 0;
}
function resetTaskFilters() { $('task-search').value = ''; $('task-scope').value = 'step'; }
function chooseRun(id, end = false) {
  const changed = state.runId !== id;
  stop(); state.runId = id; state.stepIndex = end ? run().metrics.length - 1 : firstTaskStepIndex(run()); state.taskId = null; state.stage = end ? 4 : 0;
  $('run-select').value = id; resetTaskFilters();
  if (changed) {
    renderStepBars();
    TrainingMonitor.configure(run(), (event) => {
      if (event.recordId) openArchivedRecord(event.recordId, false);
      else { stop(); state.stage = 3; chooseStep(run().metrics.findIndex((m) => m.step === event.step)); }
    });
  }
  [...$('lineage').children].forEach((card) => {
    const selected = card.dataset.run === id;
    card.classList.toggle('current', selected); card.setAttribute('aria-pressed', String(selected));
  });
  $('step-slider').max = run().metrics.length; render();
}
function chooseStep(index) { state.stepIndex = Math.max(0, Math.min(run().metrics.length - 1, index)); state.taskId = null; render(); }
function chooseTask(t, inspect = true) {
  if (!t) return;
  stop(); state.taskId = t.id;
  state.stepIndex = run().metrics.findIndex((m) => m.step === t.step);
  if (inspect && (state.stage > 2 || state.stage < 0)) state.stage = 0;
  render();
}
function openArchivedRecord(id, scroll = true) {
  const archivedRun = state.data.runs.find((r) => r.tasks.some((t) => t.id === id));
  if (!archivedRun) return;
  if (state.runId !== archivedRun.id) chooseRun(archivedRun.id);
  $('task-search').value = ''; $('task-scope').value = 'run'; state.stage = 0;
  chooseTask(archivedRun.tasks.find((t) => t.id === id));
  if (scroll) {
    $('explorer').scrollIntoView({ behavior: globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start' });
    $('inspector').tabIndex = -1; $('inspector').focus({ preventScroll: true });
  }
}
function restoreArchiveFragment() {
  if (!state.data) return;
  const hash = globalThis.location?.hash || '';
  const requested = hash.match(/^#record=(.+)$/)?.[1];
  if (requested) {
    let id; try { id = decodeURIComponent(requested); } catch { return; }
    openArchivedRecord(id);
  } else if (hash === '#interval-skills') {
    openIntervalTrace();
  } else if (hash === '#palindrome-story') {
    stop(); $('palindrome-story').scrollIntoView({ behavior: 'instant', block: 'start' });
  }
}
globalThis.addEventListener?.('hashchange', restoreArchiveFragment);
function visibleTasks() {
  const query = $('task-search').value.trim().toLowerCase();
  return run().tasks.filter((t) => ($('task-scope').value === 'run' || t.step === metric().step) && (!query || `${t.description} ${t.code} ${t.inputs.join(' ')}`.toLowerCase().includes(query)));
}
function renderTasks() {
  const query = $('task-search').value.trim().toLowerCase();
  const available = visibleTasks();
  const currentStepTasks = available.filter((t) => t.step === metric().step);
  if (!currentStepTasks.some((t) => t.id === state.taskId)) state.taskId = (currentStepTasks.find((t) => t.solve_rate === .5) || currentStepTasks[0])?.id ?? null;
  $('task-count').textContent = `${available.length} / ${run().tasks.length} saved`;
  const focusedTaskId = document.activeElement?.dataset?.taskId;
  const list = $('task-list'); list.replaceChildren();
  available.forEach((t) => {
    const button = el('button', `task-item${t.id === state.taskId ? ' selected' : ''}`); button.type = 'button'; button.setAttribute('aria-pressed', String(t.id === state.taskId));
    button.dataset.taskId = t.id;
    button.append(el('strong', '', taskName(t)), el('span', '', `STEP ${String(t.step).padStart(2, '0')} · ${count(t.inputs.length, 'input').toUpperCase()} · ${Math.round(t.solve_rate * run().config.solves_per_task)}/${run().config.solves_per_task} PASS`));
    button.addEventListener('click', () => chooseTask(t)); list.append(button);
    if (t.id === focusedTaskId) button.focus({ preventScroll: true });
  });
  if (!available.length) list.append(el('p', 'empty', query ? 'No saved tasks match this search.' : 'No new learnable task was saved at this step. Try another step or choose Whole run.'));
}
function renderStage() {
  const r = run(), m = metric(), t = task(), out = state.outcomes.runs[r.id];
  const taskIndex = r.tasks.findIndex((entry) => entry.id === state.taskId);
  $('task-navigation').hidden = state.stage < 0 || state.stage > 2 || taskIndex < 0;
  $('task-position').textContent = `SAVED TASK ${taskIndex + 1} / ${r.tasks.length}`;
  $('prev-task').disabled = taskIndex <= 0;
  $('next-task').disabled = taskIndex < 0 || taskIndex === r.tasks.length - 1;
  document.querySelectorAll('[data-stage]').forEach((button) => { const selected = Number(button.dataset.stage) === state.stage; button.classList.toggle('active', selected); button.setAttribute('aria-pressed', String(selected)); });
  $('predator').classList.toggle('selected', state.stage === -1);
  $('predator').setAttribute('aria-pressed', String(state.stage === -1));
  const titles = [
    ['01 / MUTATE · PROPOSER INSTANCE', 'A task the model wrote.', 'The proposer sees earlier tasks from the buffer and writes a new task, a reference solution, and test inputs.'],
    ['02 / SELECT · EXECUTION SANDBOX', 'The reference survived execution.', 'A Python sandbox runs the reference solution on the proposed inputs to check the task, without calling the model.'],
    ['03 / SURVIVE · SOLVER INSTANCE', 'Which answers passed?', 'The solver sees the task and one example test, never the reference code, and its answers are graded by running tests.'],
    ['04 / INHERIT · SHARED POLICY', 'A recorded learning step.', 'GRPO uses rewards based on test results to update the same model used by the proposer and solver.'],
    ['05 / EVOLVE · CHECKPOINT HANDOFF', 'What the model carried forward.', 'The updated adapter (the learned changes to the model) and saved tasks become the starting point for the next round.'],
  ];
  const [role, title, explanation] = titles[state.stage] || ['PREDATOR / NO RECORDED INSTANCE', 'No fabricated attacker trace.'];
  $('inspector-role').textContent = role; $('inspector-title').textContent = title;
  const content = $('inspector-content'); content.replaceChildren();
  $('download-record').disabled = false;
  let source = `${r.sources['metrics.jsonl'].path} · step ${m.step}`;
  if (state.stage === -1) {
    const empty = el('div', 'no-data'); empty.append(el('strong', '', 'These real SPS runs had no Predator.'), el('p', '', 'The proposer and solver used fresh contexts of the same policy. No attacker inputs, attacker outputs, or attacker model calls were recorded. The branch stays visible to match the Darwin architecture, but it is not part of this replay.'));
    content.append(empty, rawDetails('Inspect the implemented attacker prompt — source code only, not a run artifact', state.data.templates.predator_implementation));
    source = 'Predator source: darwin/prompts.py · implementation only; not executed in these runs';
  } else if (state.stage === 0 || state.stage === 1 || state.stage === 2) {
    if (!t) { content.append(el('p', 'empty', 'No saved task is selected. Browse another step, clear the search, or choose Whole run.')); }
    else {
      content.append(el('p', 'description', t.description));
      const meta = el('div', 'record-meta'); [taskName(t), `step ${t.step}`, count(t.inputs.length, 'saved input'), `${Math.round(t.solve_rate * r.config.solves_per_task)}/${r.config.solves_per_task} solver samples passed`].forEach((text) => meta.append(el('span', '', text))); content.append(meta);
      source = `${r.sources['task_buffer.jsonl'].path}:${t.source_line} · exact saved record`;
      if (state.stage === 0) {
        content.append(codeBlock('MODEL-WRITTEN REFERENCE SOLUTION / PYTHON', t.code), rawDetails('Proposer prompt template — from the original SPS implementation', state.data.templates.build_proposer_messages));
      } else if (state.stage === 1) {
        const list = el('ol', 'test-inputs'); t.inputs.forEach((input, i) => { const li = el('li'); li.append(el('span', '', String(i + 1).padStart(2, '0')), el('code', '', input)); list.append(li); });
        content.append(list, note('These are the exact input literals saved with the task. The original run executed the reference before admitting the task. Expected-output text and rejected proposals were not persisted; this page does not re-run the code.'), rawDetails('Exact saved task fields', t));
      } else {
        const total = r.config.solves_per_task, passed = Math.round(t.solve_rate * total), failed = total - passed;
        const summary = el('div', 'pass-summary', percent(t.solve_rate)); summary.append(el('small', '', 'of solver samples passed'));
        const bar = el('div', 'grade-bar'); const yes = el('span', 'pass'); yes.style.flex = passed; const no = el('span'); no.style.flex = failed; bar.append(yes, no);
        const labels = el('div', 'grade-label'); labels.append(el('span', '', `${passed} passed`), el('span', '', `${failed} failed`));
        content.append(summary, bar, labels, note('Recorded aggregate, not a made-up transcript. Individual solver programs and sample order were not saved. Mixed success made this task useful for learning.'), grid([['Step-wide solver pass', percent(m.solver_pass_rate)], ['Saved task solve_rate', t.solve_rate], ['Samples per task', total]]), rawDetails('Solver prompt template — original implementation', state.data.templates.build_solver_messages));
      }
    }
  } else if (state.stage === 3) {
    const displayedMetrics = Object.fromEntries(Object.entries(m).filter(([key]) => key !== 'loss'));
    content.append(grid([['Training sequences', m.n_updates], ['Solver pass', percent(m.solver_pass_rate)], ['Policy change (KL)', m.kl], ['Learnable evaluations', m.learnable_tasks], ['Task buffer', m.buffer_size], ['Step duration', `${m.elapsed_s}s`]]), note('“Training sequences” is the saved n_updates field: the number of cached training samples, not a count of optimizer steps. Passing and failing answers can both contribute. Learnable evaluations can include replayed tasks.'), rawDetails('Recorded per-step training metrics', displayedMetrics), rawDetails('Saved training configuration', r.config));
  } else {
    const checkpoint = RunEvidence.checkpoint(r, out);
    content.append(note(`SELECTED SNAPSHOT · STEP ${checkpoint.step}. This is the end of the included archive, not the current timeline step ${m.step}. The policy carried a buffer of ${checkpoint.metric.buffer_size}: ${r.initial_buffer_size} initial examples plus ${checkpoint.saved_task_count} newly saved learnable tasks. No later generation is included.`));
    if (checkpoint.adapter_path) content.append(codeBlock('SAVED ADAPTER / SELECTED CHECKPOINT', checkpoint.adapter_path));
    else content.append(note(`Step ${checkpoint.step} was not a checkpoint-save step. No adapter path is claimed for this snapshot.`));
    if (checkpoint.evaluation) {
      content.append(grid([['HumanEval base', `${out.humaneval[0].toFixed(1)}%`], [`HumanEval step ${out.step}`, `${out.humaneval[1].toFixed(1)}%`], ['Evaluation mode', out.humaneval_mode]]), note(out.note));
      const a = el('a', 'text-link', 'Open the recorded held-out evaluation ↗'); a.href = out.url; a.target = '_blank'; a.rel = 'noreferrer'; content.append(a);
    } else content.append(note('No matching held-out evaluation is included for this snapshot. Browse the real tasks and recorded training metrics instead.'));
    source = `${r.sources['config.json'].path} · selected snapshot step ${checkpoint.step}; evaluations, when present, come from the supplied final report`;
  }
  $('source-line').textContent = source;
  TrainingMonitor.render(r, m, t, state.stage);
}
function openIntervalTrace() {
  if (!state.data?.runs.some((r) => r.id === 'sps_c3base_r1')) return;
  if (state.runId !== 'sps_c3base_r1') chooseRun('sps_c3base_r1');
  ExampleTrace.open();
}
$('skill-example-nav').addEventListener('click', (event) => {
  if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || !state.data) return;
  event.preventDefault();
  openIntervalTrace();
});
function renderOutcomes() {
  $('lineage').replaceChildren();
  state.data.runs.forEach((r) => {
    const out = state.outcomes.runs[r.id];
    const card = el('button', 'generation'); card.type = 'button'; card.dataset.run = r.id;
    card.append(el('small', '', `BASE → STEP ${r.selected_step} / SEED ${r.seed}`), el('strong', '', runLabel(r)));
    if (out?.step === r.selected_step) card.append(el('span', '', `HumanEval ${out.humaneval[0].toFixed(1)} → ${out.humaneval[1].toFixed(1)}% · ${out.humaneval_mode}`), el('span', '', `MBPP ${out.mbpp[0].toFixed(1)} → ${out.mbpp[1].toFixed(1)}% · ${out.mbpp_mode}`));
    else card.append(el('span', '', 'Held-out evaluation unavailable for this snapshot. Recorded tasks and metrics are still browsable.'));
    card.append(el('span', 'generation-path', `${r.tasks.length} saved tasks · ${r.metrics.length} recorded steps · independently trained, not generations of one another`));
    card.addEventListener('click', () => chooseRun(r.id, true)); $('lineage').append(card);
  });
}
function renderStepBars() {
  $('step-bars').replaceChildren(...run().metrics.map((entry, index) => {
    const bar = el('button'); bar.type = 'button';
    bar.setAttribute('aria-label', `Step ${entry.step}: ${percent(entry.solver_pass_rate)} solver pass rate`);
    const fill = el('span'); fill.style.height = `${entry.solver_pass_rate * 100}%`; bar.append(fill);
    bar.title = `Step ${entry.step} · ${percent(entry.solver_pass_rate)} solver pass`;
    bar.addEventListener('click', () => { stop(); chooseStep(index); }); return bar;
  }));
}
function render() {
  const r = run(), m = metric();
  $('model-label').textContent = r.model.replace('Qwen/', '');
  $('run-provenance').textContent = `seed ${r.seed} · Self-Play Solver (SPS) records · through checkpoint ${r.selected_step}`;
  $('step-slider').value = state.stepIndex + 1; $('step-label').textContent = `${String(m.step).padStart(2, '0')} / ${r.metrics.length}`;
  stageStat('stat-mutate', count(m.proposals, 'proposal'), `${m.proposals} new`);
  stageStat('stat-select', count(Math.round(m.valid_task_rate * m.proposals), 'task evaluation'), `${Math.round(m.valid_task_rate * m.proposals)} checks`);
  stageStat('stat-survive', `${percent(m.solver_pass_rate)} solver pass`, `${percent(m.solver_pass_rate)} pass`);
  stageStat('stat-inherit', count(m.n_updates, 'training sequence'), `${m.n_updates} seqs`);
  stageStat('stat-evolve', `${count(m.buffer_size, 'task')} in buffer`, count(m.buffer_size, 'task'));
  $('step-evidence').textContent = `STEP ${m.step} · ${count(m.proposals, 'new proposal')} · verified-task evaluations may include replay · ${count(m.learnable_tasks, 'learnable evaluation')} · ${count(r.tasks.filter((t) => t.step === m.step).length, 'newly saved task')} · ${m.elapsed_s}s`;
  [...$('step-bars').children].forEach((bar, index) => {
    const selected = index === state.stepIndex;
    bar.classList.toggle('current', selected); bar.setAttribute('aria-pressed', String(selected));
  });
  $('prev-step').disabled = state.stepIndex === 0; $('next-step').disabled = state.stepIndex === r.metrics.length - 1;
  renderTasks(); renderStage(); revealStage();
}
document.querySelectorAll('[data-stage]').forEach((b) => b.addEventListener('click', () => { if (!state.data) return; stop(); setStage(Number(b.dataset.stage)); }));
$('predator').addEventListener('click', () => { if (!state.data) return; stop(); setStage(-1); });
$('run-select').addEventListener('change', (e) => chooseRun(e.target.value));
$('step-slider').addEventListener('input', (e) => { stop(); chooseStep(Number(e.target.value) - 1); });
$('prev-step').addEventListener('click', () => { stop(); chooseStep(state.stepIndex - 1); });
$('next-step').addEventListener('click', () => { stop(); chooseStep(state.stepIndex + 1); });
['task-search', 'task-scope'].forEach((id) => $(id).addEventListener(id === 'task-search' ? 'input' : 'change', () => {
  if (!state.data) return;
  const available = visibleTasks();
  const selected = available.find((t) => t.id === state.taskId) || available.find((t) => t.step === metric().step) || available[0];
  if (selected) chooseTask(selected, false);
  else { stop(); state.taskId = null; render(); }
}));
[['prev-task', -1], ['next-task', 1]].forEach(([id, direction]) => $(id).addEventListener('click', () => {
  const index = run().tasks.findIndex((t) => t.id === state.taskId);
  if (index < 0 || !run().tasks[index + direction]) return;
  $('task-search').value = ''; $('task-scope').value = 'run';
  chooseTask(run().tasks[index + direction]);
}));
$('play').addEventListener('click', () => {
  if (state.timer && state.playbackMode === 'flow') { stop(true); return; }
  const resumed = state.paused && state.playbackMode === 'flow';
  stop(); state.playbackMode = 'flow';
  if (!resumed) resetTaskFilters();
  if (state.stage < 0) setStage(0);
  else if (state.stage === 4 && !resumed) {
    state.stage = 0;
    chooseStep(state.stepIndex === run().metrics.length - 1 ? 0 : state.stepIndex + 1);
  }
  render();
  $('play').textContent = 'Ⅱ Pause replay';
  document.body.classList.add('replaying');
  state.timer = setInterval(() => {
    if (state.stage === 4) {
      if (state.stepIndex === run().metrics.length - 1) { stop(); return; }
      state.stage = 0; chooseStep(state.stepIndex + 1);
    } else setStage(state.stage + 1);
  }, 2200);
});
function toggleTrainingReplay() {
  if (!state.data) return;
  if (state.timer && state.playbackMode === 'training') { stop(true); return; }
  const resumed = state.paused && state.playbackMode === 'training';
  stop(); state.playbackMode = 'training';
  if (!resumed) resetTaskFilters();
  state.stage = 3;
  if (!resumed) chooseStep(0); else renderStage();
  $('training-play').textContent = 'Ⅱ Pause training';
  document.body.classList.add('replaying');
  state.timer = setInterval(() => {
    if (state.stepIndex === run().metrics.length - 1) { stop(); return; }
    chooseStep(state.stepIndex + 1);
  }, Number($('training-speed').value) || 1200);
}
$('training-play').addEventListener('click', toggleTrainingReplay);
$('training-speed').addEventListener('change', () => {
  if (state.timer && state.playbackMode === 'training') { stop(true); toggleTrainingReplay(); }
});
$('chart-metric').addEventListener('change', () => { if (state.data) TrainingMonitor.render(run(), metric(), task(), state.stage); });
document.querySelectorAll('[data-instance-stage]').forEach((button) => button.addEventListener('click', () => {
  if (!state.data) return;
  stop(); setStage(Number(button.dataset.instanceStage));
  $('explorer').scrollIntoView({ behavior: globalThis.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth', block: 'start' });
  $('inspector').tabIndex = -1; $('inspector').focus({ preventScroll: true });
}));
$('download-record').addEventListener('click', () => {
  const data = { ...RunEvidence.record(run(), metric(), task(), state.stage, state.data.templates, state.outcomes.runs[run().id]), limitations: state.data.limitations };
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' }));
  const a = el('a'); a.href = url; a.download = `${run().id}-${state.stage < 0 ? 'predator-source' : `step-${data.metric.step}`}.json`; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(url), 1000);
});
async function init() {
  try {
    const [data, outcomes] = await Promise.all([
      fetch('runs.json').then((response) => { if (!response.ok) throw new Error('Recorded data unavailable'); return response.json(); }),
      fetch('outcomes.json').then((response) => response.ok ? response.json() : null).catch(() => null),
    ]);
    state.data = data; state.outcomes = outcomes?.runs ? outcomes : { runs: {} };
    state.data.runs = state.data.runs.filter((r) => r.metrics?.length);
    if (!state.data.runs.length) throw new Error('No recorded steps are available');
    $('run-select').replaceChildren(...state.data.runs.map((r) => new Option(`${runLabel(r)} · selected step ${r.selected_step}`, r.id)));
    ['run-select', 'step-slider', 'play', 'training-play'].forEach((id) => { $(id).disabled = false; });
    $('archive-total').textContent = `${state.data.runs.length} selected runs · ${state.data.runs.reduce((n, r) => n + r.metrics.length, 0)} steps · ${state.data.runs.reduce((n, r) => n + r.tasks.length, 0)} model-written tasks`;
    renderOutcomes();
    chooseRun(state.data.runs[0].id);
    PalindromeStory.render(state.data, openArchivedRecord);
    restoreArchiveFragment();
  } catch (error) { $('load-error').hidden = false; console.error(error); }
}
init();
