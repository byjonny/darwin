/* The monitor only renders saved numbers and source records. It never runs model code. */
const TrainingMonitor = {
  fields: {
    solver_pass_rate: { label: 'Solver pass rate', percent: true },
    buffer_size: { label: 'Task memory' },
    kl: { label: 'KL divergence' },
    prop_reward_mean: { label: 'Proposer reward' },
  },
  format(value, field = '') {
    if (!Number.isFinite(value)) return '—';
    if (this.fields[field]?.percent) return `${(value * 100).toFixed(1)}%`;
    if (value === 0) return '0';
    if (Math.abs(value) < 0.0001) return value.toExponential(2);
    return Number(value.toPrecision(4)).toString();
  },
  project(metrics, field, width = 520, height = 190) {
    const values = metrics.map((m) => m[field]).filter(Number.isFinite);
    if (!values.length) return [];
    let low = Math.min(...values), high = Math.max(...values);
    const pad = high === low ? Math.max(Math.abs(low) * 0.1, 0.0001) : (high - low) * 0.12;
    low -= pad; high += pad;
    const first = Math.min(...metrics.map((m) => m.step)), last = Math.max(...metrics.map((m) => m.step));
    return metrics.map((m) => Number.isFinite(m[field]) ? {
      step: m.step, value: m[field], low, high,
      x: 62 + (m.step - first) / (last - first || 1) * (width - 77),
      y: 12 + (high - m[field]) / (high - low) * (height - 37),
    } : null);
  },
  path(points) {
    let drawing = false;
    return points.map((point) => {
      if (!point) { drawing = false; return ''; }
      const command = drawing ? 'L' : 'M'; drawing = true;
      return `${command}${point.x.toFixed(2)},${point.y.toFixed(2)}`;
    }).join(' ');
  },
  events(run) {
    const palindrome = [
      ['sps_c3base_r1:70', 'Reference misses punctuation'],
      ['sps_c3base_r1:126', 'Reference handles punctuation'],
      ['sps_c3base_r1:141', 'Task adds a second return value'],
    ].map(([id, title]) => ({ task: run.tasks.find((t) => t.id === id), title }));
    if (palindrome.every((event) => event.task)) return palindrome.map(({ task, title }) => ({ step: task.step, recordId: task.id, title }));
    const first = run.tasks[0];
    const largest = run.metrics.reduce((best, metric) => {
      const count = run.tasks.filter((t) => t.step === metric.step).length;
      return count > best.count ? { step: metric.step, count } : best;
    }, { step: run.metrics[0].step, count: 0 });
    const events = [];
    if (first) events.push({ step: first.step, recordId: first.id, title: 'First newly saved learnable task' });
    if (largest.count) events.push({ step: largest.step, recordId: run.tasks.find((t) => t.step === largest.step).id, title: `Largest saved batch · ${largest.count} tasks` });
    events.push({ step: run.metrics.at(-1).step, title: 'Selected archive snapshot' });
    return events.filter((event, index) => events.findIndex((other) => other.step === event.step) === index);
  },
  configure(run, select) {
    const events = document.getElementById('behavior-events'); events.replaceChildren();
    this.events(run).forEach((event) => {
      const button = document.createElement('button'); button.type = 'button'; button.className = 'behavior-event';
      button.dataset.eventStep = String(event.step); button.setAttribute('aria-controls', 'metric-chart inspector');
      const small = document.createElement('small'); small.textContent = `STEP ${String(event.step).padStart(2, '0')}`;
      const title = document.createElement('strong'); title.textContent = event.title;
      button.append(small, title); button.addEventListener('click', () => select(event)); events.append(button);
    });
    if (!this.observer && typeof ResizeObserver !== 'undefined') {
      this.observer = new ResizeObserver(() => { if (this.last) this.chart(this.last.run, this.last.metric); });
      this.observer.observe(document.getElementById('metric-chart'));
    }
  },
  chart(run, metric) {
    const field = document.getElementById('chart-metric').value || 'solver_pass_rate';
    const svg = document.getElementById('metric-chart');
    const width = Math.max(220, svg.clientWidth || 520), height = 190;
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
    svg.setAttribute('aria-label', `${this.fields[field].label} at recorded step ${metric.step}: ${this.format(metric[field], field)}. Dim line: full archive; green: through the selected step.`);
    svg.replaceChildren();
    const node = (tag, attrs, text) => {
      const result = document.createElementNS('http://www.w3.org/2000/svg', tag);
      Object.entries(attrs).forEach(([key, value]) => result.setAttribute(key, String(value)));
      if (text !== undefined) result.textContent = text;
      svg.append(result); return result;
    };
    const points = this.project(run.metrics, field, width, height);
    const finite = points.filter(Boolean);
    if (!finite.length) { node('text', { x: 12, y: 90 }, 'This metric was not recorded.'); return; }
    [0, 0.5, 1].forEach((fraction) => {
      const y = 12 + fraction * (height - 37), value = finite[0].high - fraction * (finite[0].high - finite[0].low);
      node('line', { class: 'chart-grid', x1: 62, x2: width - 15, y1: y, y2: y });
      node('text', { x: 54, y: y + 4, 'text-anchor': 'end' }, this.format(value, field));
    });
    node('path', { class: 'chart-full', d: this.path(points) });
    node('path', { class: 'chart-past', d: this.path(points.map((point) => point && point.step <= metric.step ? point : null)) });
    const current = points.find((point) => point?.step === metric.step);
    if (current) {
      node('line', { class: 'chart-cursor', x1: current.x, x2: current.x, y1: 8, y2: height - 25 });
      node('circle', { cx: current.x, cy: current.y, r: 8, fill: '#a2ff5b19' });
      node('circle', { cx: current.x, cy: current.y, r: 3.5, fill: '#a2ff5b', stroke: '#0b100a', 'stroke-width': 1.5 });
    }
    const labels = [run.metrics[0], run.metrics[Math.floor((run.metrics.length - 1) / 2)], run.metrics.at(-1)];
    labels.filter((m, index) => labels.findIndex((other) => other.step === m.step) === index).forEach((m) => {
      const x = 62 + (m.step - run.metrics[0].step) / (run.metrics.at(-1).step - run.metrics[0].step || 1) * (width - 77);
      node('text', { x, y: height - 5, 'text-anchor': 'middle' }, `S${String(m.step).padStart(2, '0')}`);
    });
  },
  render(run, metric, task, stage) {
    this.last = { run, metric };
    if (typeof ExampleTrace !== 'undefined') ExampleTrace.sync(run);
    const text = (id, value) => { document.getElementById(id).textContent = value; };
    const field = document.getElementById('chart-metric').value || 'solver_pass_rate';
    text('policy-model', run.model.replace('Qwen/', ''));
    text('instance-step', `RECORDED STEP ${String(metric.step).padStart(2, '0')}`);
    text('instance-proposals', `${metric.proposals} candidates`);
    text('instance-function', task ? (task.code.match(/^\s*(?:async\s+)?def\s+(\w+)/m)?.[1] || 'Saved reference') + '()' : 'No new saved task at this step');
    text('instance-solver-rate', `${this.format(metric.solver_pass_rate, 'solver_pass_rate')} step-wide pass`);
    const samples = run.config.solves_per_task, passed = task ? Math.round(task.solve_rate * samples) : 0;
    const grades = document.getElementById('instance-grades'); grades.replaceChildren();
    grades.setAttribute('aria-label', task ? `${passed} of ${samples} samples passed; aggregate counts, not sample order` : 'No task grades selected');
    for (let i = 0; i < (task ? samples : 0); i++) { const dot = document.createElement('i'); dot.className = i < passed ? 'pass' : ''; grades.append(dot); }
    text('instance-samples', task ? `${passed}/${samples} on selected task · aggregate` : 'No saved task at this step');
    text('instance-sequences', `${metric.n_updates} sequences`);
    text('instance-update', metric.n_updates ? 'GRPO weight update' : 'No training samples this step');
    text('chart-value', this.format(metric[field], field));
    text('chart-step', `STEP ${String(metric.step).padStart(2, '0')} / ${run.metrics.length}`);
    text('training-kl', this.format(metric.kl, 'kl'));
    text('training-pass', this.format(metric.solver_pass_rate, 'solver_pass_rate')); text('training-buffer', `${metric.buffer_size} tasks`);
    text('behavior-variation', `${run.tasks.filter((t) => t.step === metric.step).length} tasks`);
    text('behavior-selection', task ? `${passed}/${samples} passed` : 'No saved task');
    text('behavior-inheritance', `${metric.buffer_size} tasks`);
    document.querySelectorAll('[data-instance-stage]').forEach((button) => button.setAttribute('aria-pressed', String(Number(button.dataset.instanceStage) === stage)));
    document.querySelectorAll('[data-event-step]').forEach((button) => button.setAttribute('aria-pressed', String(Number(button.dataset.eventStep) === metric.step)));
    this.chart(run, metric);
  },
};
if (typeof module !== 'undefined' && module.exports) module.exports = TrainingMonitor;
