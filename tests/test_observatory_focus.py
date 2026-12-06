import shutil
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(shutil.which("node") is None, reason="JavaScript runtime required")
def test_step_bars_and_outcome_cards_keep_their_button_nodes():
    subprocess.run(
        ["node", "-e", r"""
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInNewContext} = require('node:vm');

class Element {
    constructor() {
        this.handlers = {};
        this.children = [];
        this.dataset = {};
        this.style = {};
        this.attributes = {};
        this.classList = {toggle() {}, remove() {}, add() {}};
    }
    addEventListener(type, fn) { this.handlers[type] = fn; }
    setAttribute(name, value) { this.attributes[name] = value; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
    focus() {}
    scrollIntoView() { this.scrolled = true; }
}
const elements = new Map();
const element = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
};
const document = {
    body: new Element(),
    getElementById: element,
    querySelectorAll: () => [],
    querySelector: () => null,
    createElement: () => new Element(),
    createElementNS: () => new Element(),
};

let tick, cadence;
(async () => {
    const sandbox = {
        document, Option: class {}, clearInterval() {}, setInterval(fn, delay) { tick = fn; cadence = delay; return 1; },
        fetch: async url => ({ok: true, json: async () => JSON.parse(readFileSync('web/' + url))}),
        console,
    };
    await runInNewContext(readFileSync('web/evidence.js', 'utf8') + '\n' + readFileSync('web/story.js', 'utf8') + '\n' + readFileSync('web/example-trace.js', 'utf8') + '\n' + readFileSync('web/monitor.js', 'utf8') + '\n' + readFileSync('web/flow.js', 'utf8'), sandbox);
    const bars = element('step-bars');
    const firstBar = bars.children[0];
    const nextBar = bars.children[1];
    nextBar.handlers.click();
    assert.equal(bars.children[1], nextBar);
    assert.equal(firstBar.attributes['aria-pressed'], 'false');
    assert.equal(nextBar.attributes['aria-pressed'], 'true');
    assert.equal(element('step-label').textContent, '02 / 20');

    const lineage = element('lineage');
    const firstCard = lineage.children[0];
    const secondCard = lineage.children[1];
    secondCard.handlers.click();
    assert.equal(lineage.children[1], secondCard);
    assert.equal(firstCard.attributes['aria-pressed'], 'false');
    assert.equal(secondCard.attributes['aria-pressed'], 'true');
    assert.equal(element('run-select').value, secondCard.dataset.run);
    assert.notEqual(bars.children[0], firstBar);
    assert.equal(bars.children.at(-1).attributes['aria-pressed'], 'true');
    assert.ok(element('inspector-role').textContent.includes('EVOLVE'));
    element('task-scope').value = 'run';
    element('task-scope').handlers.change();
    assert.ok(element('inspector-role').textContent.includes('EVOLVE'));
    sandbox.setStage(0);
    bars.children[6].handlers.click();
    element('play').handlers.click();
    for (let stage = 0; stage < 4; stage++) tick();
    assert.ok(element('inspector-role').textContent.includes('EVOLVE'));
    element('play').handlers.click();
    assert.ok(element('play').textContent.includes('Resume'));
    element('play').handlers.click();
    assert.ok(element('inspector-role').textContent.includes('EVOLVE'));
    tick();
    assert.equal(element('step-label').textContent, '08 / 20');
    assert.ok(element('inspector-role').textContent.includes('MUTATE'));
    element('play').handlers.click();
    bars.children[19].handlers.click();
    element('play').handlers.click();
    for (let stage = 0; stage < 4; stage++) tick();
    element('play').handlers.click();
    element('play').handlers.click();
    tick();
    assert.equal(element('step-label').textContent, '20 / 20');
    assert.ok(element('inspector-role').textContent.includes('EVOLVE'));
    assert.equal(element('play').textContent, '▶ Replay flow');
    element('play').handlers.click();
    assert.equal(element('step-label').textContent, '01 / 20');
    assert.ok(element('inspector-role').textContent.includes('MUTATE'));
    sandbox.openArchivedRecord('sps_c3base_r1:70', false);
    assert.equal(element('step-label').textContent, '07 / 20');
    assert.ok(element('source-line').textContent.includes('task_buffer.jsonl:70'));
    const link = element('story-cards').children[1].children.at(-1);
    for (const modifier of ['metaKey', 'ctrlKey', 'shiftKey', 'altKey']) {
        let prevented = false;
        link.handlers.click({button: 0, [modifier]: true, preventDefault() { prevented = true; }});
        assert.equal(prevented, false);
        assert.equal(element('step-label').textContent, '07 / 20');
    }
    sandbox.location = {hash: '#palindrome-story'};
    link.handlers.click({button: 0});
    assert.equal(element('step-label').textContent, '07 / 20');
    sandbox.location.hash = '#record=sps_c3base_r1%3A126';
    sandbox.restoreArchiveFragment();
    assert.equal(element('step-label').textContent, '15 / 20');
    assert.ok(element('source-line').textContent.includes('task_buffer.jsonl:126'));
    bars.children[6].handlers.click();
    link.handlers.click({button: 0});
    assert.equal(element('step-label').textContent, '15 / 20');
    sandbox.location.hash = '#record=sps_c3base_r1%3A70';
    sandbox.restoreArchiveFragment();
    assert.equal(element('step-label').textContent, '07 / 20');
    sandbox.location.hash = '#palindrome-story';
    sandbox.restoreArchiveFragment();
    assert.equal(element('palindrome-story').scrolled, true);
    element('task-search').value = '__no_saved_record__';
    element('task-scope').value = 'run';
    element('training-play').handlers.click();
    assert.equal(element('task-search').value, '');
    assert.equal(element('task-scope').value, 'step');
    assert.equal(element('step-label').textContent, '01 / 20');
    assert.ok(element('inspector-role').textContent.includes('INHERIT'));
    assert.equal(cadence, 1200);
    tick();
    assert.equal(element('step-label').textContent, '02 / 20');
    element('training-play').handlers.click();
    assert.ok(element('training-play').textContent.includes('Resume'));
    element('training-speed').value = '600';
    element('training-play').handlers.click();
    assert.equal(element('step-label').textContent, '02 / 20');
    assert.equal(cadence, 600);
    tick();
    assert.equal(element('step-label').textContent, '03 / 20');
    const archive = JSON.parse(readFileSync('web/runs.json'));
    const step3 = archive.runs[1].metrics[2];
    assert.equal(element('chart-value').textContent, `${(step3.solver_pass_rate * 100).toFixed(1)}%`);
    const inspectorText = node => [node.textContent || '', ...node.children.map(inspectorText)].join(' ');
    assert.doesNotMatch(inspectorText(element('inspector-content')), /\bloss\b/i);
    assert.equal(element('training-buffer').textContent, `${step3.buffer_size} tasks`);
    assert.equal(element('instance-sequences').textContent, `${step3.n_updates} sequences`);
    element('chart-metric').value = 'kl';
    element('chart-metric').handlers.change();
    assert.equal(Number(element('chart-value').textContent), step3.kl);
    assert.ok(element('metric-chart').attributes['aria-label'].includes('KL divergence at recorded step 3'));
    element('play').handlers.click();
    assert.equal(cadence, 2200);
    assert.equal(element('training-play').textContent, '▶ Replay training');
    element('training-play').handlers.click();
    assert.equal(element('step-label').textContent, '01 / 20');
    assert.equal(element('play').textContent, '▶ Replay flow');
    for (let index = 0; index < 20; index++) tick();
    assert.equal(element('step-label').textContent, '20 / 20');
    assert.equal(element('training-play').textContent, '▶ Replay training');
    const behaviorMarker = element('behavior-events').children[1];
    behaviorMarker.handlers.click();
    assert.equal(element('step-label').textContent, '15 / 20');
    assert.ok(element('source-line').textContent.includes('task_buffer.jsonl:126'));
    assert.equal(element('behavior-events').children[1], behaviorMarker);
    firstCard.handlers.click();
    assert.equal(element('training-play').textContent, '▶ Replay training');
    assert.equal(element('chart-step').textContent, 'STEP 20 / 20');
    assert.ok(element('policy-model').textContent.includes('1.5B'));
    element('run-select').handlers.change({target: {value: 'sps_c15base_r1'}});
    assert.equal(element('chart-step').textContent, 'STEP 03 / 20');
    element('task-search').value = '__no_saved_record__';
    element('task-scope').value = 'run';
    element('play').handlers.click();
    assert.equal(element('task-search').value, '');
    assert.equal(element('task-scope').value, 'step');
    assert.ok(element('instance-function').textContent.includes('lcs'));
    element('play').handlers.click();
    element('task-scope').value = 'run';
    element('training-play').handlers.click();
    assert.equal(element('step-label').textContent, '01 / 20');
    assert.equal(element('instance-function').textContent, 'No new saved task at this step');
    tick(); tick();
    assert.equal(element('step-label').textContent, '03 / 20');
    assert.ok(element('instance-function').textContent.includes('lcs'));
    element('training-play').handlers.click();
    assert.ok(element('training-play').textContent.includes('Resume'));
    element('play').handlers.click();
    assert.equal(element('training-play').textContent, '▶ Replay training');
    element('play').handlers.click();
    assert.ok(element('play').textContent.includes('Resume'));
    element('training-play').handlers.click();
    assert.equal(element('play').textContent, '▶ Replay flow');
    assert.equal(element('step-label').textContent, '01 / 20');
    assert.equal(element('example-trace-marker').hidden, true);
    let exampleNavigationPrevented = false;
    element('skill-example-nav').handlers.click({preventDefault() { exampleNavigationPrevented = true; }});
    assert.equal(exampleNavigationPrevented, false);
    assert.equal(element('run-select').value, 'sps_c3base_r1');
    assert.equal(element('example-trace-marker').hidden, false);
    assert.equal(element('example-trace').hidden, false);
    assert.equal(element('example-trace-marker').attributes['aria-expanded'], 'true');
    assert.equal(element('example-trace-type').hidden, true);
    assert.equal(element('example-trace-list').children.length, 5);
    assert.equal(element('example-trace-function').textContent, 'merge_intervals()');
    const archiveBeforeExample = runInNewContext('JSON.stringify(state.data.runs)', sandbox);
    const chartBeforeExample = element('chart-value').textContent;
    const exampleRows = element('example-trace-list').children;
    exampleRows[3].handlers.click();
    assert.equal(element('example-trace-function').textContent, 'merge()');
    assert.ok(inspectorText(element('example-trace-content')).includes('4/4 solver samples passed'));
    const calls = element('example-trace-content').children.find(node => node.className === 'example-trace-calls');
    calls.children[1].handlers.click();
    assert.equal(element('example-trace-function').textContent, 'overlaps()');
    assert.equal(element('example-trace-list').children[1], exampleRows[1]);
    exampleRows[4].handlers.click();
    assert.ok(inspectorText(element('example-trace-content')).includes('No solver score'));
    assert.equal(element('chart-value').textContent, chartBeforeExample);
    assert.equal(runInNewContext('JSON.stringify(state.data.runs)', sandbox), archiveBeforeExample);
    const exampleRecords = JSON.parse(runInNewContext('JSON.stringify(ExampleTrace.records)', sandbox));
    assert.ok(exampleRecords.every(record => record.illustrative && record.source === 'authored-example'));
    assert.doesNotMatch(JSON.stringify(exampleRecords), /https?:|modal|sps_c3base/);
    firstCard.handlers.click();
    assert.equal(element('example-trace').hidden, true);
    assert.equal(element('example-trace-marker').hidden, true);
    assert.equal(element('example-trace-marker').attributes['aria-expanded'], 'false');
    sandbox.location.hash = '#interval-skills';
    sandbox.restoreArchiveFragment();
    assert.equal(element('run-select').value, 'sps_c3base_r1');
    assert.equal(element('example-trace').hidden, false);
    assert.equal(element('example-trace-function').textContent, 'merge_intervals()');
})().catch(error => { console.error(error); process.exitCode = 1; });
"""],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )
