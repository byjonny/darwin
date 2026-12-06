"""The UI must report real verifier outcomes and never imply real training."""

import json

from darwin.observatory import export_demo


def test_recorded_attack_ablation_matches_real_sandbox(tmp_path):
    output = tmp_path / "demo.json"
    data = export_demo(output, generations=1, steps=1)
    assert json.loads(output.read_text()) == data
    assert data["model"] == "DryRunBackend"
    attack, baseline = [run["generations"][0] for run in data["runs"]]
    attack_metrics = attack["metrics"][0]
    baseline_metrics = baseline["metrics"][0]
    assert attack_metrics["solver_pass_rate"] == 0.5
    assert baseline_metrics["solver_pass_rate"] == 1.0
    assert attack["tasks"] and not baseline["tasks"]
    assert attack["examples"][0]["solutions"][1]["orig_passed"]
    assert not attack["examples"][0]["solutions"][1]["attack_passed"]
    assert attack["examples"][0]["attack_asserts"]
    assert not baseline["examples"][0]["attack_asserts"]
    assert {event["role"] for event in attack["events"]} == {"proposer", "attacker", "solver"}
    assert "attacker" not in {event["role"] for event in baseline["events"]}
    assert attack["checkpoint"] == "gen_1/final"
    assert attack["parent"] is None
