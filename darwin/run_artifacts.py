"""Export saved SPS records for the read-only model-flow browser; never execute them."""

import argparse
import ast
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from darwin.prompts import build_attacker_messages


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def export_runs(root: Path, prompt_source: Path, selected_runs: list[str] | None = None, through_step: int | None = None) -> dict:
    """Retain every saved task and metric, with exact source paths and checksums."""
    import inspect

    runs = []
    for directory in sorted(root.glob("sps_*")):
        if selected_runs is not None and directory.name not in selected_runs:
            continue
        if not (directory / "config.json").is_file():
            continue
        config = json.loads((directory / "config.json").read_text())
        metrics = read_jsonl(directory / "metrics.jsonl")
        tasks = read_jsonl(directory / "task_buffer.jsonl")
        if through_step is not None:
            metrics = [metric for metric in metrics if metric["step"] <= through_step]
            tasks = [task for task in tasks if task["step"] <= through_step]
        counts = Counter(task["step"] for task in tasks)
        parent = config.get("init_adapter")
        sources = {}
        for name in ("config.json", "metrics.jsonl", "task_buffer.jsonl"):
            content = (directory / name).read_bytes()
            sources[name] = {
                "path": f"asp-modal-vol:/runs/{directory.name}/{name}",
                "sha256": hashlib.sha256(content).hexdigest(),
                "bytes": len(content),
            }
        runs.append({
            "id": directory.name,
            "model": config["model_name"],
            "seed": config["seed"],
            "round": int(directory.name.split("_r")[1].split("_")[0]),
            "selected_step": metrics[-1]["step"],
            "parent": PurePosixPath(parent).parent.name if parent else None,
            "initial_buffer_size": metrics[0]["buffer_size"] - counts[metrics[0]["step"]],
            "config": config,
            "metrics": metrics,
            "tasks": [{**task, "source_line": i, "id": f"{directory.name}:{i}"} for i, task in enumerate(tasks, 1)],
            "sources": sources,
        })
    source = prompt_source.read_text()
    templates = {
        node.name: ast.get_source_segment(source, node)
        for node in ast.parse(source).body
        if isinstance(node, ast.FunctionDef) and node.name in {"build_proposer_messages", "build_solver_messages"}
    }
    return {
        "schema_version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "source": "Saved overnight SPS artifacts from Modal Account 1 / asp-modal-vol",
        "limitations": [
            "Only learnable tasks were persisted; rejected proposals and solver program text were not saved.",
            "Per-task solve_rate is an aggregate over solves_per_task samples, not a per-sample transcript.",
            "valid_task_rate includes replayed tasks and can exceed 1; it is not a new-proposal acceptance probability.",
            "No Predator / attacker step ran in these SPS records.",
        ],
        "templates": {**templates, "predator_implementation": inspect.getsource(build_attacker_messages)},
        "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--prompt-source", required=True, type=Path)
    parser.add_argument("--output", type=Path, default=Path("web/runs.json"))
    parser.add_argument("--runs", nargs="+")
    parser.add_argument("--through-step", type=int)
    args = parser.parse_args()
    data = export_runs(args.root, args.prompt_source, args.runs, args.through_step)
    args.output.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    print(f"Exported {len(data['runs'])} runs, {sum(len(r['metrics']) for r in data['runs'])} steps, {sum(len(r['tasks']) for r in data['runs'])} saved tasks")


if __name__ == "__main__":
    main()
