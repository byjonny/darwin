"""Export real, zero-GPU loop executions for the static Darwin Observatory.

The recorded policy is deliberately scripted. Sandbox results are real; model
training is not. No model weights, GPU, API key, or external service is used.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from darwin.cli import DryRunBackend
from darwin.config import DarwinConfig
from darwin.loop import run_rsi_generations
from darwin.prompts import extract_python_code, parse_attack_inputs, parse_proposal
from darwin.sandbox import execute_reference, grade_solution, make_asserts, verify_attack_inputs


class RecordingBackend(DryRunBackend):
    """Capture the actual policy calls without changing the loop or its rewards."""

    def __init__(self):
        super().__init__()
        self.events = []

    def generate(self, messages_list, **kwargs):
        groups = super().generate(messages_list, **kwargs)
        self.events.append({
            "role": kwargs["role"],
            "prompts": messages_list,
            "outputs": [[text for _, _, text in group] for group in groups],
        })
        return groups


def export_demo(output: Path, generations: int = 3, steps: int = 3) -> dict:
    runs = []
    with TemporaryDirectory(prefix="darwin-observatory-") as temp:
        for attack in (True, False):
            backends = []

            def factory(_cfg):
                backend = RecordingBackend()
                backends.append(backend)
                return backend

            cfg = DarwinConfig(
                output_dir=str(Path(temp) / ("attack" if attack else "baseline")),
                num_steps=steps,
                proposals_per_step=2,
                samples_per_proposal=2,
                attacks_per_task=2,
                solves_per_task=4,
                enable_attack=attack,
                save_every=steps,
            )
            summaries = run_rsi_generations(cfg, num_generations=generations, backend_factory=factory)
            recordings = []
            for summary, backend in zip(summaries, backends):
                directory = Path(summary["metrics_path"]).parent
                metrics = [json.loads(row) for row in (directory / "metrics.jsonl").read_text().splitlines()]
                buffer = directory / "task_buffer.jsonl"
                tasks = [json.loads(row) for row in buffer.read_text().splitlines()] if buffer.exists() else []
                new_task_count = sum(row["learnable_tasks"] for row in metrics)
                tasks = tasks[-new_task_count:] if new_task_count else []
                examples = []
                width = 3 if attack else 2
                for index in range(steps):
                    events = backend.events[index * width:(index + 1) * width]
                    proposal = parse_proposal(events[0]["outputs"][0][0])
                    outputs = execute_reference(proposal)
                    original = make_asserts(proposal["fn"], proposal["inputs"], outputs)
                    attack_asserts = []
                    if attack:
                        candidates = parse_attack_inputs(events[1]["outputs"][0][0], proposal["inputs"])
                        inputs, values = verify_attack_inputs(proposal, candidates)
                        attack_asserts = make_asserts(proposal["fn"], inputs, values)
                    solutions = []
                    for completion in events[-1]["outputs"][0]:
                        code = extract_python_code(completion)
                        solutions.append({"code": code, **asdict(grade_solution(code, original, attack_asserts))})
                    examples.append({
                        "proposal": proposal,
                        "original_asserts": original,
                        "attack_asserts": attack_asserts,
                        "solutions": solutions,
                    })
                recordings.append({
                    "generation": summary["generation"],
                    "metrics": metrics,
                    "tasks": tasks,
                    "events": backend.events,
                    "examples": examples,
                    "checkpoint": f"gen_{summary['generation']}/final",
                    "parent": f"gen_{summary['generation'] - 1}/final" if summary["generation"] > 1 else None,
                })
            runs.append({"id": "attack" if attack else "baseline", "attack": attack, "generations": recordings})
    data = {
        "schema_version": 1,
        "source": "Recorded CPU execution with DryRunBackend; no model training or GPU usage.",
        "model": "DryRunBackend",
        "architecture_model": "Qwen2.5-Coder-1.5B-Instruct",
        "runs": runs,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("web/demo.json"))
    args = parser.parse_args()
    export_demo(args.output)


if __name__ == "__main__":
    main()
