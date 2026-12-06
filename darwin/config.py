"""Configuration for Darwin Loop RSI training."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional


@dataclass
class DarwinConfig:
    """Hyperparameters and infrastructure settings for a Darwin Loop generation."""

    # Model & checkpointing
    model_name: str = "Qwen/Qwen2.5-Coder-1.5B-Instruct"
    init_adapter: Optional[str] = None
    init_buffer: Optional[str] = None
    output_dir: str = "runs/darwin_g1"

    # Loop schedule
    num_steps: int = 40
    proposals_per_step: int = 8
    samples_per_proposal: int = 4
    attacks_per_task: int = 2
    solves_per_task: int = 4
    ref_examples: int = 3
    replay_per_step: int = 0

    # Role toggles (enables exact ablations: e.g. disable attack for plain SPS baseline)
    enable_attack: bool = True
    train_proposer: bool = True
    train_attacker: bool = True
    max_attack_inputs_per_task: int = 6

    # GRPO / LoRA optimization
    learning_rate: float = 5e-5
    lora_r: int = 16
    lora_alpha: int = 32
    kl_coef: float = 0.005
    clip_eps: float = 0.2
    clip_eps_high: float = 0.28
    ppo_epochs: int = 1

    # Decoding
    max_new_tokens: int = 512
    attack_max_new_tokens: int = 256
    temperature: float = 0.9
    top_p: float = 0.95
    gen_batch_size: int = 32

    # Sandbox execution
    exec_timeout_s: float = 4.0
    max_workers: int = 16

    # Logging / reproducibility
    save_every: int = 10
    seed: int = 7

    def to_json(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2) + "\n", encoding="utf-8")

    @classmethod
    def from_json(cls, path: Path) -> "DarwinConfig":
        return cls(**json.loads(path.read_text(encoding="utf-8")))
