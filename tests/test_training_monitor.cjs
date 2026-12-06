const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const monitor = require('../web/monitor.js');
const archive = JSON.parse(readFileSync(new URL('../web/runs.json', `file://${__filename}`)));

test('plotting keeps negative losses, zero values and missing samples distinct', () => {
  const points = monitor.project([{step: 1, loss: -0.02}, {step: 2, loss: null}, {step: 3, loss: 0}], 'loss', 320);
  assert.equal(points[1], null);
  assert.equal(points[0].value, -0.02);
  assert.equal(points[2].value, 0);
  assert.ok(points[0].y > points[2].y);
  assert.equal((monitor.path(points).match(/M/g) || []).length, 2);
  assert.equal(monitor.format(null), '—');
  assert.equal(monitor.format(0), '0');
  assert.equal(monitor.format(0.75, 'solver_pass_rate'), '75.0%');
});

test('constant and single-step archives have finite coordinates without manufactured samples', () => {
  for (const metrics of [[{step: 8, loss: 0}], [{step: 1, loss: 0}, {step: 2, loss: 0}]]) {
    const points = monitor.project(metrics, 'loss', 240);
    assert.equal(points.length, metrics.length);
    assert.ok(points.every((point) => Number.isFinite(point.x) && Number.isFinite(point.y)));
  }
  assert.deepEqual(monitor.project([{step: 1}], 'loss'), []);
});

test('all four traces preserve every real metric and stay in their plot bounds', () => {
  for (const run of archive.runs) for (const field of Object.keys(monitor.fields)) {
    const points = monitor.project(run.metrics, field, 280);
    points.forEach((point, index) => {
      assert.equal(point.value, run.metrics[index][field]);
      assert.equal(point.step, run.metrics[index].step);
      assert.ok(point.x >= 62 && point.x <= 265);
      assert.ok(point.y >= 12 && point.y <= 165);
    });
  }
});

test('behavior markers only point to records actually contained in their own run', () => {
  for (const run of archive.runs) for (const event of monitor.events(run)) {
    assert.ok(run.metrics.some((metric) => metric.step === event.step));
    if (event.recordId) assert.ok(run.tasks.some((task) => task.id === event.recordId && task.step === event.step));
  }
  const coder3 = archive.runs.find((run) => run.id === 'sps_c3base_r1');
  assert.deepEqual(monitor.events(coder3).map((event) => event.step), [7, 15, 18]);
  const partial = {...coder3, metrics: coder3.metrics.slice(0, 4), tasks: coder3.tasks.filter((task) => task.step <= 4)};
  assert.ok(monitor.events(partial).every((event) => event.step <= 4));
  assert.ok(monitor.events(partial).every((event) => !event.title.includes('punctuation')));
});
