const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const root = path.join(__dirname, '..');
const context = vm.createContext({});
vm.runInContext(fs.readFileSync(path.join(root, 'web/evidence.js'), 'utf8'), context);
const evidence = vm.runInContext('RunEvidence', context);
const archive = JSON.parse(fs.readFileSync(path.join(root, 'web/runs.json')));
const outcomes = JSON.parse(fs.readFileSync(path.join(root, 'web/outcomes.json'))).runs;
const run = archive.runs[0];

test('Evolve downloads the evaluated checkpoint even when the timeline is at step 1', () => {
  const record = evidence.record(run, run.metrics[0], run.tasks[0], 4, archive.templates, outcomes[run.id]);
  assert.equal(record.metric.step, 20);
  assert.equal(record.evaluation.step, record.metric.step);
  assert.ok(record.adapter_path.endsWith('/checkpoint-20'));
  assert.equal(record.saved_task_count + record.initial_buffer_size, record.metric.buffer_size);
  assert.equal(record.selected_task, undefined);
});

test('a partial export never manufactures a checkpoint or reuses step-20 scores', () => {
  for (const step of [10, 12]) {
    const partial = { ...run, selected_step: step, metrics: run.metrics.filter((m) => m.step <= step), tasks: run.tasks.filter((t) => t.step <= step) };
    const record = evidence.checkpoint(partial, outcomes[run.id]);
    assert.equal(record.step, step);
    assert.equal(record.evaluation, null);
    assert.equal(record.adapter_path, step === 10 ? `${run.config.output_dir}/checkpoint-10` : null);
  }
  const disabled = { ...run, config: { ...run.config, num_steps: 20, save_every: 0 } };
  assert.equal(evidence.checkpoint(disabled, null).adapter_path, null);
});

test('Predator downloads only the displayed implementation, never invented run evidence', () => {
  const record = evidence.record(run, run.metrics[0], run.tasks[0], -1, archive.templates);
  assert.equal(record.recorded, false);
  assert.equal(record.implementation_only, true);
  assert.equal(record.code, archive.templates.predator_implementation);
  assert.equal(record.metric, undefined);
  assert.equal(record.selected_task, undefined);
});

test('task records cannot combine solver grades with metrics from another step', () => {
  const task = run.tasks[0];
  const sameStep = run.metrics.find((m) => m.step === task.step);
  const record = evidence.record(run, sameStep, task, 2, archive.templates);
  assert.equal(record.selected_task.id, task.id);
  assert.equal(record.selected_task.step, record.metric.step);
  assert.equal(evidence.record(run, run.metrics[0], task, 2, archive.templates).selected_task, null);
});

test('recorded tasks stay usable without a held-out outcome report', () => {
  const record = evidence.checkpoint(run, undefined);
  assert.equal(record.evaluation, null);
  assert.equal(record.step, 20);
  assert.ok(record.metric.buffer_size > 0);
});
