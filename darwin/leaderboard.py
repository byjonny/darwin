"""Convert the supplied overnight leaderboard into a static, deduplicated dataset."""

import argparse
import json
import re
from pathlib import Path


def parse_leaderboard(source: str) -> list[dict]:
    rows = []
    seen = set()
    for line in source.splitlines():
        if not line.startswith("| "):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) != 11 or cells[0] == "Checkpoint":
            continue
        checkpoint, model = cells[:2]
        if checkpoint in seen:
            continue
        seen.add(checkpoint)
        metrics = [float(value) if value not in ("–", "—", "-") else None for value in cells[2:9]]
        method = "Control" if checkpoint.startswith("fmt_") else "SPS" if "_sps_" in checkpoint else "ASP" if "_asp_" in checkpoint else "Base"
        link = re.search(r"\]\((https://modal.com/[^)]+)\)", cells[10])
        rows.append({
            "id": checkpoint, "model": model, "method": method,
            **dict(zip(("human_authored", "human_edited", "qwen7b", "bsb", "mbpp60", "mbpp", "humaneval"), metrics)),
            "verdict": cells[9], "url": link.group(1) if link else None,
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, default=Path("web/results.json"))
    args = parser.parse_args()
    rows = parse_leaderboard(args.source.read_text())
    args.output.write_text(json.dumps({"source": "Overnight RSI self-play final leaderboard", "runs": rows}, indent=2) + "\n")
    print(f"Exported {len(rows)} unique evaluations")


if __name__ == "__main__":
    main()
