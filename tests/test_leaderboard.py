import json
from pathlib import Path

from darwin.attacker_example import verify
from darwin.leaderboard import parse_leaderboard


def test_overnight_results_are_deduplicated_and_preserve_full_eval_scores():
    rows = parse_leaderboard((Path(__file__).parent / "fixtures" / "leaderboard.md").read_text())
    assert len(rows) == len({row["id"] for row in rows})
    by_id = {row["id"]: row for row in rows}
    assert by_id["v2_sps_1p5b_r3_checkpoint-40"]["humaneval"] == 72.6
    assert by_id["v2_sps_1p5b_r3_checkpoint-40"]["mbpp"] == 69.3
    assert by_id["v2_base_1p5b"]["humaneval"] == 67.1
    assert by_id["fmt_base_c15"]["bsb"] is None
    assert all(row["url"].startswith("https://modal.com/") for row in rows)
    assert json.loads((Path(__file__).parent / "fixtures" / "results.json").read_text())["runs"] == rows


def test_attacker_example_exposes_negative_number_shortcut():
    first, second = verify()
    assert (first["expected"], first["shortcut"]) == (2, -4)
    assert (second["expected"], second["shortcut"]) == (4, -6)
