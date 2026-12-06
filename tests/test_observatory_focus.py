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
        this.classList = {toggle() {}, remove() {}};
    }
    addEventListener(type, fn) { this.handlers[type] = fn; }
    setAttribute(name, value) { this.attributes[name] = value; }
    append(...children) { this.children.push(...children); }
    replaceChildren(...children) { this.children = children; }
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
};

(async () => {
    await runInNewContext(readFileSync('web/evidence.js', 'utf8') + '\n' + readFileSync('web/flow.js', 'utf8'), {
        document, Option: class {}, clearInterval,
        fetch: async url => ({ok: true, json: async () => JSON.parse(readFileSync('web/' + url))}),
        console,
    });
    const bars = element('step-bars');
    assert.equal(element('step-label').textContent, '03 / 20');
    assert.ok(element('task-list').children.some(button => button.attributes['aria-pressed'] === 'true'));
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
    assert.equal(element('step-label').textContent, '20 / 20');
    firstCard.handlers.click();
    assert.equal(element('step-label').textContent, '20 / 20');
    element('run-select').handlers.change({target: {value: firstCard.dataset.run}});
    assert.equal(element('step-label').textContent, '03 / 20');
})().catch(error => { console.error(error); process.exitCode = 1; });
"""],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )
