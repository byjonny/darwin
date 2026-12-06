import ast
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from darwin.sandbox import verify_attack_inputs


@pytest.mark.skipif(shutil.which("node") is None, reason="JavaScript runtime required")
def test_featured_outputs_match_saved_and_shortened_reference_code():
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        ["node", "-e", """
const fs = require('node:fs'), vm = require('node:vm');
const context = vm.createContext({});
vm.runInContext(fs.readFileSync('web/story.js', 'utf8'), context);
const story = vm.runInContext('PalindromeStory', context);
const archive = JSON.parse(fs.readFileSync('web/runs.json'));
const tasks = archive.runs.flatMap(r => r.tasks);
console.log(JSON.stringify({
    cases: story.cases,
    tasks: story.records.map(r => {
        const task = tasks.find(t => t.id === r.id);
        return {...task, shortened: story.compact(task.code)};
    }),
}));
"""],
        cwd=root, check=True, capture_output=True, text=True,
    )
    story = json.loads(result.stdout)
    assert [task["step"] for task in story["tasks"]] == [7, 15, 18]
    for index, task in enumerate(story["tasks"]):
        inputs = [repr(case["input"]) for case in story["cases"]]
        expected = [case["outputs"][index] for case in story["cases"]]
        for code in (task["code"], task["shortened"]):
            fn = next(n.name for n in ast.parse(code).body if isinstance(n, ast.FunctionDef))
            valid, outputs = verify_attack_inputs({"code": code, "fn": fn}, inputs)
            assert valid == inputs
            assert outputs == expected
