"""CLI entry points for Darwin Loop: local dry-run, GPU training, and evaluation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, List, Tuple

from darwin.config import DarwinConfig
from darwin.loop import run_generation, run_rsi_generations


class DryRunBackend:
    """Zero-GPU deterministic mock policy backend for testing the full Darwin Loop locally."""

    def __init__(self) -> None:
        self.updates: List[Tuple[int, str]] = []
        self._prop_idx = 0

    def generate(
        self,
        messages_list: List[Any],
        *,
        num_return_sequences: int,
        max_new_tokens: int,
        temperature: float,
        top_p: float,
        batch_size: int,
        role: str = "",
    ) -> List[List[Tuple[Any, int, str]]]:
        groups: List[List[Tuple[Any, int, str]]] = []
        for idx, _ in enumerate(messages_list):
            grp: List[Tuple[Any, int, str]] = []
            for s in range(num_return_sequences):
                if role == "proposer":
                    self._prop_idx += 1
                    if s == 0:
                        txt = (
                            "### Task\n"
                            "Write a function `clamp_sum(nums, limit)` that returns the sum of all numbers in `nums` "
                            "after clamping each number to at most `limit` (ignoring negatives).\n"
                            "### Code\n```python\n"
                            "def clamp_sum(nums, limit):\n"
                            "    return sum(min(x, limit) for x in nums if x > 0)\n"
                            "```\n"
                            "### Inputs\n```python\n"
                            "([1, 5, 10], 4)\n"
                            "([2, 3], 10)\n"
                            "([], 5)\n"
                            "([7, 8, 9], 3)\n"
                            "```"
                        )
                    else:
                        txt = "invalid proposal without required sections"
                elif role == "attacker":
                    if s == 0:
                        txt = "```python\n([-5, -1, 3], 2)\n([0, -10, 5], 4)\n```"
                    else:
                        txt = "```python\nnot_a_literal(\n```"
                else:
                    # Half of solver attempts forget to ignore negatives (caught by Attack!),
                    # and half implement the full spec correctly -> 0 < solve_rate < 1.
                    if s % 2 == 0:
                        txt = (
                            "```python\n"
                            "def clamp_sum(nums, limit):\n"
                            "    return sum(min(x, limit) for x in nums if x > 0)\n"
                            "```"
                        )
                    else:
                        txt = (
                            "```python\n"
                            "def clamp_sum(nums, limit):\n"
                            "    return sum(min(x, limit) for x in nums)\n"
                            "```"
                        )
                grp.append((f"{role}:{idx}:{s}", 4, txt))
            groups.append(grp)
        return groups

    def grpo_update(
        self,
        train_samples: List[Tuple[Any, int, float, str]],
        *,
        ppo_epochs: int = 1,
        clip_eps: float = 0.2,
        clip_eps_high: float = 0.28,
        kl_coef: float = 0.005,
    ) -> Tuple[int, float, float]:
        self.updates.append((len(train_samples), ",".join(sorted({r for _, _, _, r in train_samples}))))
        return len(train_samples), 0.0, 0.0

    def save(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        (path / "dry_run_marker.json").write_text(
            json.dumps({"updates": len(self.updates)}, indent=2) + "\n", encoding="utf-8"
        )


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="darwin", description="Darwin Loop RSI CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_dry = sub.add_parser("dry-run", help="Run a zero-GPU smoke test of the full Darwin Loop")
    p_dry.add_argument("--generations", type=int, default=2)
    p_dry.add_argument("--steps", type=int, default=2)
    p_dry.add_argument("--output-dir", default="runs/dry_run")
    p_dry.add_argument("--no-attack", action="store_true")

    p_tr = sub.add_parser("train", help="Run Darwin Loop GPU training locally")
    p_tr.add_argument("--model", default="Qwen/Qwen2.5-Coder-1.5B-Instruct")
    p_tr.add_argument("--generations", type=int, default=1)
    p_tr.add_argument("--steps", type=int, default=40)
    p_tr.add_argument("--output-dir", default="runs/darwin")
    p_tr.add_argument("--init-adapter", default=None)
    p_tr.add_argument("--init-buffer", default=None)
    p_tr.add_argument("--no-attack", action="store_true")
    p_tr.add_argument("--seed", type=int, default=7)

    args = parser.parse_args(argv)

    if args.cmd == "dry-run":
        cfg = DarwinConfig(
            output_dir=args.output_dir,
            num_steps=args.steps,
            proposals_per_step=2,
            samples_per_proposal=2,
            attacks_per_task=2,
            solves_per_task=4,
            enable_attack=not args.no_attack,
            save_every=args.steps,
        )
        summaries = run_rsi_generations(
            cfg, num_generations=args.generations, backend_factory=lambda _: DryRunBackend()
        )
        print(json.dumps(summaries, indent=2))
        return 0

    if args.cmd == "train":
        cfg = DarwinConfig(
            model_name=args.model,
            output_dir=args.output_dir,
            num_steps=args.steps,
            init_adapter=args.init_adapter,
            init_buffer=args.init_buffer,
            enable_attack=not args.no_attack,
            seed=args.seed,
        )
        if args.generations == 1:
            res = run_generation(cfg)
        else:
            res = run_rsi_generations(cfg, num_generations=args.generations)
        print(json.dumps(res, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
