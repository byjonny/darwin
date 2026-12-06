const $ = (id) => document.getElementById(id);
const fmt = (n) => n == null ? '—' : n.toFixed(1);
const examples = {
  attack: ['# Hand-written attacker: target negative inputs\ndef attack_inputs():\n    return [\n        ([-5, -1, 3], 2),\n        ([0, -10, 5], 4),\n    ]', 'Two adversarial inputs reveal the shortcut.'],
  shortcut: ['# Passes positive-only examples, fails negatives\ndef shortcut_solver(nums, limit):\n    return sum(min(x, limit) for x in nums)\n\n# ([-5, -1, 3], 2) → -4  (wrong)\n# ([0, -10, 5], 4) → -6  (wrong)', 'Positive-only tests miss this incorrect solution.'],
  correct: ['# Filter non-positive values before summing\ndef correct_solver(nums, limit):\n    return sum(\n        min(x, limit)\n        for x in nums if x > 0\n    )\n\n# Both attack inputs now pass: 2 and 4.', 'The added tests distinguish correct behavior.'],
};
function showCode(name, focus = false) {
  document.querySelectorAll('[data-code]').forEach((button) => {
    const selected = button.dataset.code === name;
    button.setAttribute('aria-selected', String(selected));
    button.tabIndex = selected ? 0 : -1;
    if (focus && selected) button.focus();
  });
  $('example-code').textContent = examples[name][0];
  $('code-caption').textContent = examples[name][1];
  $('code-body').setAttribute('aria-labelledby', `tab-${name}`);
}
document.querySelectorAll('[data-code]').forEach((button) => {
  button.addEventListener('click', () => showCode(button.dataset.code));
  button.addEventListener('keydown', (event) => {
    if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    const keys = Object.keys(examples);
    const i = event.key === 'Home' ? 0 : event.key === 'End' ? 2 : (keys.indexOf(button.dataset.code) + (event.key === 'ArrowRight' ? 1 : 2)) % 3;
    showCode(keys[i], true);
  });
});
showCode('attack');
function cell(row, value) { const td = row.insertCell(); td.textContent = value; return td; }
async function init() {
  try {
    const response = await fetch('results.json');
    if (!response.ok) throw new Error(`Results HTTP ${response.status}`);
    const { runs } = await response.json();
    const byId = Object.fromEntries(runs.map((run) => [run.id, run]));
    const choices = [
      ['v2_sps_1p5b_r3_checkpoint-40', '1.5B · SPS · Seed 7 · Round 3 final'],
      ['v2_sps_1p5b_r3_s11_checkpoint-20', '1.5B · SPS · Seed 11 · Round 3 final (step 20)'],
      ['v2_sps_1p5b_r2_checkpoint-40', '1.5B · SPS · Seed 7 · Round 2 final'],
      ['v2_sps_1p5b_r1_checkpoint-40', '1.5B · SPS · Seed 7 · Round 1 final'],
      ['v2_sps_1p5b_r3_checkpoint-10', '1.5B · SPS · Seed 7 · Round 3 step 10 · Exploratory peak'],
      ['v2_asp_1p5b_r1_checkpoint-40', '1.5B · ASP · Round 1 final'],
      ['v2_asp_3b_r2_lowlr_final', '3B · ASP · Low-LR round 2 final'],
    ].filter(([id]) => byId[id]);
    $('checkpoint').replaceChildren(...choices.map(([id, label]) => new Option(label, id)));
    $('checkpoint').disabled = false;
    function renderMetrics() {
      const run = byId[$('checkpoint').value];
      const base = byId[run.model.includes('1.5B') ? 'v2_base_1p5b' : 'v2_base_3b'];
      $('selection-note').textContent = run.id.endsWith('r3_checkpoint-10') ? 'Exploratory peak: selected after evaluating four round-3 checkpoints. Not the final checkpoint or a replicated +12.2-point result.' : 'Final checkpoint comparison, not the best intermediate score. Changes are percentage points versus the matching base model.';
      $('evaluation-link').href = run.url;
      $('evaluation-link').hidden = !run.url;
      $('metrics').replaceChildren();
      for (const [key, label, count] of [['humaneval', 'HumanEval', '164 tasks'], ['mbpp', 'MBPP', '257 tasks'], ['bsb', 'BugSourceBench', '3-subset mean']]) {
        const value = run[key], baseline = base[key];
        const delta = value == null || baseline == null ? null : value - baseline;
        const card = document.createElement('article'); card.className = 'metric';
        const title = document.createElement('div'); title.className = 'metric-title'; title.textContent = label;
        const sample = document.createElement('span'); sample.textContent = count; title.append(sample);
        const number = document.createElement('div'); number.className = 'metric-value'; number.textContent = fmt(value);
        if (value != null) { const pct = document.createElement('small'); pct.textContent = '%'; number.append(pct); }
        const change = document.createElement('div'); change.className = `delta ${delta == null || Math.abs(delta) < .05 ? 'neutral' : delta < 0 ? 'negative' : ''}`;
        change.textContent = delta == null ? 'Not measured' : `${delta >= 0 ? '+' : ''}${delta.toFixed(1)} points vs. base`;
        const bar = document.createElement('div'); bar.className = 'bar'; const fill = document.createElement('span'); fill.style.width = `${value ?? 0}%`; bar.append(fill);
        const foot = document.createElement('div'); foot.className = 'metric-base'; foot.textContent = `Base model: ${fmt(baseline)}%`;
        card.append(title, number, change, bar, foot); $('metrics').append(card);
      }
    }
    $('checkpoint').addEventListener('change', renderMetrics);
    renderMetrics();
    $('run-count').textContent = `${runs.length} checkpoints`;
    [...new Set(runs.map((run) => run.model))].forEach((model) => $('model-filter').add(new Option(model, model)));
    function renderTable() {
      $('all-runs').replaceChildren();
      runs.filter((run) => $('model-filter').value === 'all' || run.model === $('model-filter').value).forEach((run) => {
        const tr = document.createElement('tr');
        const name = cell(tr, '');
        if (run.url) { const a = document.createElement('a'); a.href = run.url; a.target = '_blank'; a.rel = 'noreferrer'; a.textContent = run.id; name.append(a); } else name.textContent = run.id;
        cell(tr, run.method); cell(tr, fmt(run.humaneval)); cell(tr, fmt(run.mbpp)); cell(tr, fmt(run.bsb)); cell(tr, run.verdict);
        $('all-runs').append(tr);
      });
    }
    $('model-filter').addEventListener('change', renderTable);
    renderTable();
  } catch (error) {
    $('load-error').hidden = false;
    $('selection-note').textContent = 'The recorded data is temporarily unavailable.';
    console.error(error);
  }
}
init();
