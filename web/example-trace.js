/* Authored example records, kept separate from all recorded archives and metrics. */
const ExampleTrace = (() => {
  const records = [
    {
      id: 'interval-g1-merge', generation: 1, name: 'merge_intervals', passed: 0, total: 4,
      description: 'Merge all overlapping time intervals into non-overlapping intervals. None of the solver’s four attempts passes yet.',
      codeLabel: 'TASK / PYTHON',
      code: '# Merge overlapping time intervals.\nmerge([[1,3], [2,6], [8,10]])\n# Expected: [[1,6], [8,10]]',
      inputs: ['[[1,3], [2,6], [8,10]]'], calls: [],
    },
    {
      id: 'interval-g2-overlap', generation: 2, name: 'overlaps', passed: 3, total: 4,
      description: 'Determine whether two intervals overlap or touch. A smaller task that isolates one part of the merge problem.',
      codeLabel: 'REFERENCE SOLUTION / PYTHON',
      code: 'def overlaps(a, b):\n    return a[0] <= b[1] and b[0] <= a[1]',
      inputs: ['([1,3], [2,6])', '([1,4], [4,5])'], calls: [],
    },
    {
      id: 'interval-g2-sort', generation: 2, name: 'sort_by_start', passed: 3, total: 4,
      description: 'Sort intervals by their start time. Together with overlap detection, this supplies the two building blocks needed for merging.',
      codeLabel: 'REFERENCE SOLUTION / PYTHON',
      code: 'def sort_by_start(xs):\n    return sorted(xs, key=lambda x: x[0])',
      inputs: ['[[8,10], [1,3], [2,6]]'], calls: [],
    },
    {
      id: 'interval-g3-merge', generation: 3, name: 'merge', passed: 4, total: 4,
      description: 'Merge overlapping intervals by combining the two earlier skills. Touching intervals and an empty input also pass the Predator checks.',
      codeLabel: 'SOLUTION / PYTHON',
      code: 'def merge(xs):\n    out = []\n    for x in sort_by_start(xs):\n        if out and overlaps(out[-1], x):\n            out[-1][1] = max(out[-1][1], x[1])\n        else:\n            out.append(x[:])\n    return out',
      inputs: ['[[1,3], [2,6], [8,10]]', '[[1,4], [4,5]]', '[]'],
      calls: ['interval-g2-overlap', 'interval-g2-sort'],
    },
    {
      id: 'interval-g4-free', generation: 4, name: 'free_slots', passed: null, total: null,
      description: 'Given everyone’s meetings, find the free slots in the day. The model sets itself a new task, using merge as a building block. No solver score is supplied for this task.',
      codeLabel: 'TASK SKETCH / PSEUDOCODE',
      code: 'def free_slots(meetings, day_start, day_end):\n    busy = merge(meetings)\n    return gaps_between(busy, day_start, day_end)',
      inputs: ['([[9,10], [10,11], [13,14]], 9, 17)'], calls: ['interval-g3-merge'],
    },
  ].map((record) => ({ ...record, illustrative: true, source: 'authored-example' }));
  const $ = (id) => document.getElementById(id);
  let eligible = false, opened = false, selected = 0, buttons = [], showIllustrationLabels = false;
  const marker = $('example-trace-marker'), panel = $('example-trace');
  function select(index) {
    selected = index;
    if (!buttons.length) {
      buttons = records.map((record, i) => {
        const button = el('button', 'task-item'); button.type = 'button';
        const score = record.passed === null ? 'NO SCORE' : `${record.passed}/${record.total} PASS`;
        button.append(el('strong', '', `${record.name}()`), el('span', '', `GEN ${String(record.generation).padStart(2, '0')} · ${score}`));
        button.addEventListener('click', () => select(i)); $('example-trace-list').append(button); return button;
      });
    }
    buttons.forEach((button, i) => { button.classList.toggle('selected', i === selected); button.setAttribute('aria-pressed', String(i === selected)); });
    const record = records[selected];
    $('example-trace-type').hidden = !showIllustrationLabels;
    $('example-trace-role').textContent = `GENERATION ${String(record.generation).padStart(2, '0')} / TASK TRACE`;
    $('example-trace-function').textContent = `${record.name}()`;
    const content = $('example-trace-content'); content.replaceChildren(el('p', 'description', record.description));
    const meta = el('div', 'record-meta');
    meta.append(el('span', '', `${record.inputs.length} test input${record.inputs.length === 1 ? '' : 's'}`), el('span', '', record.passed === null ? 'No solver score' : `${record.passed}/${record.total} solver samples passed`));
    content.append(meta);
    if (record.passed !== null) {
      const bar = el('div', 'grade-bar'), pass = el('span', 'pass'), fail = el('span');
      pass.style.flex = record.passed; fail.style.flex = record.total - record.passed; bar.append(pass, fail);
      bar.setAttribute('role', 'img'); bar.setAttribute('aria-label', `${record.passed} passed, ${record.total - record.passed} failed`); content.append(bar);
    }
    if (record.calls.length) {
      const calls = el('div', 'example-trace-calls'); calls.append(el('span', '', 'USES'));
      record.calls.forEach((id) => {
        const i = records.findIndex((item) => item.id === id), button = el('button', '', `${records[i].name}() ↗`);
        button.type = 'button'; button.addEventListener('click', () => { select(i); $('example-trace-inspector').focus({ preventScroll: true }); }); calls.append(button);
      });
      content.append(calls);
    }
    content.append(codeBlock(record.codeLabel, record.code));
    const inputs = el('details', 'example-trace-inputs'); inputs.append(el('summary', '', `Test inputs (${record.inputs.length})`));
    const list = el('ol', 'test-inputs'); record.inputs.forEach((input, i) => { const item = el('li'); item.append(el('span', '', String(i + 1).padStart(2, '0')), el('code', '', input)); list.append(item); });
    inputs.append(list); content.append(inputs);
    $('example-trace-source').textContent = `interval-skills / generation ${record.generation} / ${record.name}`;
  }
  function close(focus = false) {
    opened = false; panel.hidden = true; marker.setAttribute('aria-expanded', 'false');
    $('monitor-grid').classList.remove('example-trace-open'); if (focus) marker.focus();
  }
  function open() {
    if (!eligible) return;
    select(0); opened = true; panel.hidden = false; marker.setAttribute('aria-expanded', 'true');
    $('monitor-grid').classList.add('example-trace-open'); panel.focus({ preventScroll: true }); panel.scrollIntoView({ block: 'start' });
  }
  marker.addEventListener('click', () => opened ? close(true) : open());
  $('example-trace-close').addEventListener('click', () => close(true));
  panel.addEventListener('keydown', (event) => { if (event.key === 'Escape') { event.preventDefault(); close(true); } });
  $('example-trace-download').addEventListener('click', () => {
    const record = records[selected];
    const url = URL.createObjectURL(new Blob([JSON.stringify(record, null, 2)], { type: 'application/json' }));
    const link = el('a'); link.href = url; link.download = `${record.id}.json`; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  return {
    records, open,
    sync(run) { eligible = run.id === 'sps_c3base_r1'; marker.hidden = !eligible; if (!eligible && opened) close(); },
    setIllustrationLabelVisible(visible) { showIllustrationLabels = Boolean(visible); $('example-trace-type').hidden = !showIllustrationLabels; },
  };
})();
