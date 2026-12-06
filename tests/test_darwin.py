"""CPU unit and end-to-end tests for the Darwin Loop RSI environment."""

from __future__ import annotations

import json
from pathlib import Path

from darwin.cli import DryRunBackend
from darwin.cli import main as cli_main
from darwin.config import DarwinConfig
from darwin.grpo import attacker_reward, group_normalize, proposer_reward
from darwin.loop import run_generation
from darwin.prompts import (
    SEED_TASKS,
    build_attacker_messages,
    build_proposer_messages,
    build_solver_messages,
    parse_attack_inputs,
    parse_proposal,
)
from darwin.sandbox import (
    execute_reference,
    grade_solution,
    make_asserts,
    verify_attack_inputs,
    verify_script,
)


def test_parse_and_check_proposal():
    raw = (
        "### Task\n"
        "Write a function `count_pos(nums)` that counts strictly positive numbers in a list.\n"
        "### Code\n```python\n"
        "def count_pos(nums):\n"
        "    return sum(1 for x in nums if x > 0)\n"
        "```\n"
        "### Inputs\n```python\n"
        "[1, 2, 3]\n"
        "[-1, 0, 5]\n"
        "[]\n"
        "```"
    )
    prop = parse_proposal(raw)
    assert prop is not None
    assert prop["fn"] == "count_pos"
    assert prop["signature"] == "def count_pos(nums):"

    outs = execute_reference(prop)
    assert outs == ["3", "1", "0"]
    asserts = make_asserts(prop["fn"], prop["inputs"], outs)
    assert asserts == [
        "assert count_pos([1, 2, 3]) == 3",
        "assert count_pos([-1, 0, 5]) == 1",
        "assert count_pos([]) == 0",
    ]


def test_parse_proposal_rejects_banned_and_invalid():
    bad = (
        "### Task\nWrite a function that uses random numbers to pick an element.\n"
        "### Code\n```python\nimport random\ndef f(x):\n    return random.choice(x)\n```\n"
        "### Inputs\n```python\n[1, 2]\n[3, 4]\n[5, 6]\n```"
    )
    assert parse_proposal(bad) is None
    assert parse_proposal("not a valid proposal") is None


def test_attack_parsing_verification_and_catching_buggy_solver():
    prop = {
        "description": "Write a function to sum positive numbers clamped to limit.",
        "code": "def clamp_sum(nums, limit):\n    return sum(min(x, limit) for x in nums if x > 0)",
        "inputs": ["([1, 5, 10], 4)", "([2, 3], 10)", "([], 5)"],
        "fn": "clamp_sum",
        "signature": "def clamp_sum(nums, limit):",
    }
    orig_outs = execute_reference(prop)
    assert orig_outs == ["9", "5", "0"]
    orig_asserts = make_asserts(prop["fn"], prop["inputs"], orig_outs)

    attack_text = (
        "```python\n"
        "([1, 5, 10], 4)\n"  # duplicate -> filtered
        "([-5, 3], 2)\n"  # valid attack input
        "([0, -10, 5], 4)\n"  # valid attack input
        "('bad_type', 4)\n"  # crashes reference -> filtered by sandbox
        "```"
    )
    parsed_attacks = parse_attack_inputs(attack_text, prop["inputs"])
    assert len(parsed_attacks) == 3

    v_inps, v_outs = verify_attack_inputs(prop, parsed_attacks)
    assert v_inps == ["([-5, 3], 2)", "([0, -10, 5], 4)"]
    assert v_outs == ["2", "4"]
    attack_asserts = make_asserts(prop["fn"], v_inps, v_outs)

    # Shortcut solver that forgets `if x > 0`: passes original tests, caught by Attack!
    buggy_solver = "def clamp_sum(nums, limit):\n    return sum(min(x, limit) for x in nums)"
    g_buggy = grade_solution(buggy_solver, orig_asserts, attack_asserts)
    assert g_buggy.orig_passed is True
    assert g_buggy.attack_passed is False
    assert g_buggy.all_passed is False

    # Correct solver passes both original and attack tests
    g_good = grade_solution(prop["code"], orig_asserts, attack_asserts)
    assert g_good.orig_passed is True
    assert g_good.attack_passed is True
    assert g_good.all_passed is True


def test_rewards_and_group_normalize():
    assert proposer_reward(None) == -1.0
    assert proposer_reward(0.0) == 0.0
    assert proposer_reward(1.0) == 0.0
    assert abs(proposer_reward(0.25) - 0.75) < 1e-6

    assert attacker_reward(0, 2, 0) == -1.0
    assert attacker_reward(2, 2, 0) == 0.1
    assert attacker_reward(2, 2, 2) == 1.0
    assert attacker_reward(2, 2, 1) > attacker_reward(2, 2, 0)

    advs = group_normalize([1.0, 0.0, 1.0, 0.0])
    assert abs(sum(advs)) < 1e-5
    assert group_normalize([1.0, 1.0]) == [0.0, 0.0]


def test_prompt_builders():
    assert len(build_proposer_messages(SEED_TASKS)) == 1
    assert len(build_attacker_messages("desc", "def f(x):", ["1", "2"])) == 1
    assert len(build_solver_messages("desc", "assert f(1) == 1")) == 2


def test_full_darwin_loop_with_attack_and_ablation(tmp_path: Path):
    # With Attack enabled: buggy solvers are caught -> 50% solve rate -> tasks are learnable!
    cfg_attack = DarwinConfig(
        output_dir=str(tmp_path / "with_attack"),
        num_steps=2,
        proposals_per_step=2,
        samples_per_proposal=2,
        attacks_per_task=2,
        solves_per_task=4,
        enable_attack=True,
        save_every=2,
    )
    backend = DryRunBackend()
    res = run_generation(cfg_attack, backend=backend)
    last = res["last_record"]
    assert last["valid_tasks"] == 2
    assert last["attack_inputs_verified"] > 0
    assert last["attack_caught_solvers"] > 0
    assert last["solver_orig_pass_rate"] == 1.0
    assert last["solver_pass_rate"] == 0.5
    assert last["learnable_tasks"] == 2
    assert last["n_updates"] > 0
    assert Path(res["final_checkpoint"]).exists()
    assert Path(res["buffer_path"]).exists()

    # Check persisted buffer includes attack_inputs
    rows = [json.loads(ln) for ln in Path(res["buffer_path"]).read_text().splitlines() if ln.strip()]
    assert len(rows) > 0
    assert len(rows[0]["attack_inputs"]) > 0

    # Ablation with Attack disabled: buggy solvers pass all original tests -> 100% solve rate
    cfg_no_attack = DarwinConfig(
        output_dir=str(tmp_path / "no_attack"),
        num_steps=1,
        proposals_per_step=2,
        samples_per_proposal=2,
        solves_per_task=4,
        enable_attack=False,
        save_every=1,
    )
    res_no = run_generation(cfg_no_attack, backend=DryRunBackend())
    assert res_no["last_record"]["attack_inputs_verified"] == 0
    assert res_no["last_record"]["solver_pass_rate"] == 1.0
    assert res_no["last_record"]["learnable_tasks"] == 0


def test_multi_generation_rsi_and_cli_dry_run(tmp_path: Path):
    out = tmp_path / "rsi"
    rc = cli_main(["dry-run", "--generations", "3", "--steps", "1", "--output-dir", str(out)])
    assert rc == 0
    summary = json.loads((out / "generations_summary.json").read_text())
    assert len(summary) == 3
    gen2_cfg = DarwinConfig.from_json(out / "gen_2" / "config.json")
    assert gen2_cfg.init_adapter == str(out / "gen_1" / "final")
    assert gen2_cfg.init_buffer == str(out / "gen_1" / "task_buffer.jsonl")

    # Inherited tasks accumulate across generations instead of being dropped
    g1_rows = [ln for ln in (out / "gen_1" / "task_buffer.jsonl").read_text().splitlines() if ln.strip()]
    g2_rows = [ln for ln in (out / "gen_2" / "task_buffer.jsonl").read_text().splitlines() if ln.strip()]
    g3_rows = [ln for ln in (out / "gen_3" / "task_buffer.jsonl").read_text().splitlines() if ln.strip()]
    assert len(g2_rows) > len(g1_rows)
    assert len(g3_rows) > len(g2_rows)


def test_sandbox_edge_cases():
    # Inline comments and multi-tuple args produce valid executable assertions
    asserts = make_asserts("pair_sum", ["(1, 2), (3, 4)", "[1, 2]  # inline comment"], ["10", "3"])
    assert asserts == [
        "assert pair_sum((1, 2), (3, 4)) == 10",
        "assert pair_sum([1, 2]) == 3",
    ]

    # verify_script rejects sys.exit(0) bypass
    assert verify_script("import sys\nsys.exit(0)", [], ["assert False"]) is False
    assert verify_script("def add(a, b): return a + b", [], ["assert add(1, 2) == 3"]) is True

    # Attack timeout preserves orig_passed=True so attacker gets credit
    hang_on_neg = "def f(x):\n    while x < 0:\n        pass\n    return x * 2"
    g = grade_solution(hang_on_neg, ["assert f(2) == 4"], ["assert f(-1) == -2"], timeout_s=0.4)
    assert g.orig_passed is True
    assert g.attack_passed is False
    assert g.all_passed is False

