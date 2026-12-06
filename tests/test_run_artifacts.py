import json
from pathlib import Path


def test_saved_run_snapshot_preserves_lineage_and_step_buffer_accounting():
    data = json.loads((Path(__file__).parents[1] / "web" / "runs.json").read_text())
    runs = {run["id"]: run for run in data["runs"]}
    assert set(runs) == {"sps_c15base_r1", "sps_c3base_r1"}
    assert sum(len(run["tasks"]) for run in runs.values()) == 261
    for run in runs.values():
        assert len(run["metrics"]) == run["selected_step"] == 20
        assert run["metrics"][-1]["buffer_size"] == run["initial_buffer_size"] + len(run["tasks"])
        if run["parent"]:
            assert run["initial_buffer_size"] == len(runs[run["parent"]]["tasks"]) + 3
        for task in run["tasks"]:
            assert 0 < task["solve_rate"] < 1
            assert task["solve_rate"] * run["config"]["solves_per_task"] in (1, 2, 3)
            assert 1 <= task["step"] <= len(run["metrics"])
            assert "solver_code" not in task
        assert all(len(source["sha256"]) == 64 for source in run["sources"].values())
    assert "No Predator" in data["limitations"][-1]
