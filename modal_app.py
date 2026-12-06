"""Modal GPU infrastructure for Darwin Loop RSI training & held-out evaluation.

Usage:
  # Single generation on 1x H100
  modal run --detach modal_app.py::train_gen --run-name darwin_1p5b_g1 --num-steps 40

  # Multi-generation RSI chain (trained model writes the next generation)
  modal run --detach modal_app.py::train_rsi --run-name darwin_1p5b_rsi --generations 3 --num-steps 40

  # Held-out benchmark evaluation (HumanEval + MBPP-sanitized; add _cmpl/_fewshot for base models)
  modal run --detach modal_app.py::eval_benchmark --adapter-path /vol/runs/darwin_1p5b_g1/final --split humaneval_full,mbpp_full
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

import modal

APP_NAME = "darwin-rsi"
VOL_NAME = "darwin-vol"
VOL_MOUNT = "/vol"

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git")
    .pip_install(
        "torch>=2.5.0",
        "transformers>=4.49.0",
        "peft>=0.14.0",
        "accelerate>=1.3.0",
        "datasets>=3.2.0",
        "numpy>=1.26.0",
    )
    .env({"HF_HOME": f"{VOL_MOUNT}/hf_cache"})
    .add_local_python_source("darwin")
)

app = modal.App(APP_NAME, image=image)
vol = modal.Volume.from_name(VOL_NAME, create_if_missing=True)


@app.function(gpu="H100", volumes={VOL_MOUNT: vol}, timeout=14400)
def train_gen(
    model_name: str = "Qwen/Qwen2.5-Coder-1.5B-Instruct",
    init_adapter: str = "",
    init_buffer: str = "",
    run_name: str = "darwin_1p5b_g1",
    num_steps: int = 40,
    proposals_per_step: int = 8,
    samples_per_proposal: int = 4,
    attacks_per_task: int = 2,
    solves_per_task: int = 4,
    enable_attack: bool = True,
    train_proposer: bool = True,
    train_attacker: bool = True,
    learning_rate: float = 5e-5,
    kl_coef: float = 0.005,
    ppo_epochs: int = 1,
    temperature: float = 0.9,
    replay_per_step: int = 0,
    save_every: int = 10,
    seed: int = 7,
) -> Dict[str, object]:
    """Run one Darwin Loop generation on 1x H100."""
    from darwin.config import DarwinConfig
    from darwin.loop import run_generation

    vol.reload()
    cfg = DarwinConfig(
        model_name=model_name,
        init_adapter=init_adapter or None,
        init_buffer=init_buffer or None,
        output_dir=f"{VOL_MOUNT}/runs/{run_name}",
        num_steps=num_steps,
        proposals_per_step=proposals_per_step,
        samples_per_proposal=samples_per_proposal,
        attacks_per_task=attacks_per_task,
        solves_per_task=solves_per_task,
        enable_attack=enable_attack,
        train_proposer=train_proposer,
        train_attacker=train_attacker,
        learning_rate=learning_rate,
        kl_coef=kl_coef,
        ppo_epochs=ppo_epochs,
        temperature=temperature,
        replay_per_step=replay_per_step,
        save_every=save_every,
        seed=seed,
    )
    summary = run_generation(cfg)
    vol.commit()
    print(json.dumps(summary, indent=2), flush=True)
    return summary


@app.function(gpu="H100", volumes={VOL_MOUNT: vol}, timeout=28800)
def train_rsi(
    model_name: str = "Qwen/Qwen2.5-Coder-1.5B-Instruct",
    run_name: str = "darwin_1p5b_rsi",
    generations: int = 3,
    num_steps: int = 40,
    proposals_per_step: int = 8,
    samples_per_proposal: int = 4,
    attacks_per_task: int = 2,
    solves_per_task: int = 4,
    enable_attack: bool = True,
    learning_rate: float = 5e-5,
    kl_coef: float = 0.005,
    seed: int = 7,
) -> Dict[str, object]:
    """Run multiple chained Darwin Loop generations on 1x H100."""
    from darwin.config import DarwinConfig
    from darwin.loop import run_rsi_generations

    vol.reload()
    cfg = DarwinConfig(
        model_name=model_name,
        output_dir=f"{VOL_MOUNT}/runs/{run_name}",
        num_steps=num_steps,
        proposals_per_step=proposals_per_step,
        samples_per_proposal=samples_per_proposal,
        attacks_per_task=attacks_per_task,
        solves_per_task=solves_per_task,
        enable_attack=enable_attack,
        learning_rate=learning_rate,
        kl_coef=kl_coef,
        seed=seed,
    )
    summaries = run_rsi_generations(cfg, num_generations=generations)
    vol.commit()
    out = {"run_name": run_name, "generations": summaries}
    print(json.dumps(out, indent=2), flush=True)
    return out


@app.function(gpu="H100", volumes={VOL_MOUNT: vol}, timeout=3600)
def eval_benchmark(
    model_name: str = "Qwen/Qwen2.5-Coder-1.5B-Instruct",
    adapter_path: str = "",
    split: str = "humaneval_full,mbpp_full",
    max_tasks: int = 0,
    tag: str = "",
) -> Dict[str, object]:
    """Evaluate a base model or Darwin LoRA checkpoint on held-out HumanEval / MBPP."""
    from datasets import load_dataset

    from darwin.eval import (
        evaluate_humaneval,
        evaluate_humaneval_completion,
        evaluate_mbpp,
        evaluate_mbpp_fewshot,
    )
    from darwin.grpo import load_policy_and_tokenizer

    vol.reload()
    model, tokenizer = load_policy_and_tokenizer(
        model_name, adapter_path=adapter_path or None, for_training=False
    )

    def _run_split(sp: str) -> Dict[str, object]:
        n = max_tasks
        if sp.endswith("_full"):
            sp, n = sp[: -len("_full")], 0
        if sp == "humaneval":
            rows = [dict(r) for r in load_dataset("openai/openai_humaneval", split="test")]
            return evaluate_humaneval(model, tokenizer, rows[:n] if n > 0 else rows)
        if sp == "humaneval_cmpl":
            rows = [dict(r) for r in load_dataset("openai/openai_humaneval", split="test")]
            return evaluate_humaneval_completion(model, tokenizer, rows[:n] if n > 0 else rows)
        if sp == "mbpp":
            rows = [dict(r) for r in load_dataset("google-research-datasets/mbpp", "sanitized", split="test")]
            return evaluate_mbpp(model, tokenizer, rows[:n] if n > 0 else rows)
        if sp == "mbpp_fewshot":
            rows = [dict(r) for r in load_dataset("google-research-datasets/mbpp", "sanitized", split="test")]
            return evaluate_mbpp_fewshot(model, tokenizer, rows[:n] if n > 0 else rows)
        raise ValueError(f"Unknown split: {sp}")

    splits = [s.strip() for s in split.split(",") if s.strip()]
    results = {sp: _run_split(sp) for sp in splits}
    summary = {"model_name": model_name, "adapter_path": adapter_path, "results": results}

    if tag:
        out = Path(VOL_MOUNT) / "evals" / f"{tag}.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        vol.commit()

    compact = {sp: {k: v for k, v in r.items() if k != "per_task"} for sp, r in results.items()}
    print("EVAL_SUMMARY " + json.dumps({"tag": tag, "results": compact}), flush=True)
    return summary
