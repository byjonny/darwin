"""GRPO utilities, reward normalization, and LoRA policy backend for Darwin Loop."""

from __future__ import annotations

import random
from pathlib import Path
from typing import Any, List, Optional, Tuple

import numpy as np


def group_normalize(rewards: List[float], eps: float = 1e-6) -> List[float]:
    """Compute GRPO group-normalized advantages for a single prompt group."""
    if not rewards:
        return []
    arr = np.asarray(rewards, dtype=np.float32)
    std = float(arr.std())
    if std < eps:
        return [0.0] * len(rewards)
    mean = float(arr.mean())
    return [float((r - mean) / (std + eps)) for r in rewards]


def proposer_reward(solve_rate: Optional[float]) -> float:
    """AZR learnability reward: peaks at intermediate difficulty (0 < solve_rate < 1)."""
    if solve_rate is None:
        return -1.0
    if 0.0 < solve_rate < 1.0:
        return float(1.0 - solve_rate)
    return 0.0


def attacker_reward(
    num_valid_inputs: int,
    orig_pass_count: int,
    caught_by_attack_count: int,
) -> float:
    """Reward the Attacker for valid edge-case inputs that expose bugs in solvers.

    - No valid inputs (parse error / crashes reference / all duplicates): -1.0
    - Valid inputs that break solvers which passed the original tests: 0.2 + 0.8 * kill_rate
    - Valid inputs when no solver passed original tests (or none broken): 0.1
    """
    if num_valid_inputs <= 0:
        return -1.0
    if orig_pass_count <= 0:
        return 0.1
    kill_rate = float(caught_by_attack_count) / float(orig_pass_count)
    return float(0.1 + 0.9 * kill_rate) if caught_by_attack_count > 0 else 0.1


def grpo_clipped_loss(
    new_logps,
    old_logps,
    ref_logps,
    advantage: float,
    clip_eps: float = 0.2,
    clip_eps_high: Optional[float] = 0.28,
    kl_coef: float = 0.005,
):
    """Token-level asymmetric-clipped GRPO loss (DAPO clip_high) + low-variance KL."""
    import torch

    eps_hi = clip_eps if clip_eps_high is None else clip_eps_high
    log_ratio = (new_logps - old_logps).clamp(-10.0, 10.0)
    ratio = torch.exp(log_ratio)
    adv = torch.tensor(advantage, device=new_logps.device, dtype=new_logps.dtype)
    surr1 = ratio * adv
    surr2 = torch.clamp(ratio, 1.0 - clip_eps, 1.0 + eps_hi) * adv
    pg_loss = -torch.min(surr1, surr2).mean()

    ref_diff = (ref_logps - new_logps).clamp(-10.0, 10.0)
    kl = (torch.exp(ref_diff) - ref_diff - 1.0).mean()
    total_loss = pg_loss + kl_coef * kl
    return total_loss, float(kl.detach().cpu().item())


def _token_logprobs(model, input_ids, prompt_len: int):
    import torch.nn.functional as F

    out = model(input_ids=input_ids.unsqueeze(0))
    logits = out.logits[0, prompt_len - 1 : -1, :]
    target = input_ids[prompt_len:]
    log_probs = F.log_softmax(logits.float(), dim=-1)
    return log_probs.gather(dim=-1, index=target.unsqueeze(-1)).squeeze(-1)


def load_policy_and_tokenizer(
    model_name: str,
    *,
    lora_r: int = 16,
    lora_alpha: int = 32,
    adapter_path: Optional[str] = None,
    for_training: bool = True,
):
    """Load bfloat16 model + LoRA adapter for single-GPU Modal H100/A100."""
    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(model_name, trust_remote_code=True)
    if tokenizer.pad_token_id is None:
        tokenizer.pad_token = tokenizer.eos_token

    base = AutoModelForCausalLM.from_pretrained(
        model_name,
        dtype=torch.bfloat16,
        device_map="auto",
        trust_remote_code=True,
    )

    if adapter_path:
        model = PeftModel.from_pretrained(base, adapter_path, is_trainable=for_training)
        if for_training:
            model.enable_input_require_grads()
            model.gradient_checkpointing_enable()
    elif for_training:
        lora_cfg = LoraConfig(
            r=lora_r,
            lora_alpha=lora_alpha,
            lora_dropout=0.05,
            target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"],
            bias="none",
            task_type="CAUSAL_LM",
        )
        model = get_peft_model(base, lora_cfg)
        model.enable_input_require_grads()
        model.gradient_checkpointing_enable()
    else:
        model = base

    return model, tokenizer


def generate_batch(
    model,
    tokenizer,
    messages_list: List[Any],
    *,
    num_return_sequences: int = 1,
    max_new_tokens: int = 512,
    temperature: float = 0.9,
    top_p: float = 0.95,
    batch_size: int = 32,
) -> List[List[Tuple[Any, int, str]]]:
    """Batched left-padded generation; returns [[(unpadded_full_ids, prompt_len, text), ...], ...]."""
    import torch

    if not messages_list:
        return []
    model.eval()
    results: List[List[Tuple[Any, int, str]]] = []
    do_sample = temperature > 0.0
    orig_padding_side = tokenizer.padding_side
    tokenizer.padding_side = "left"

    prompt_strs = [
        msgs if isinstance(msgs, str) else tokenizer.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        for msgs in messages_list
    ]
    eff_bs = max(1, batch_size // max(1, num_return_sequences))

    try:
        for start in range(0, len(prompt_strs), eff_bs):
            chunk = prompt_strs[start : start + eff_bs]
            enc = tokenizer(chunk, return_tensors="pt", padding=True).to(model.device)
            padded_plen = int(enc["input_ids"].shape[1])

            with torch.no_grad():
                gen_ids = model.generate(
                    **enc,
                    max_new_tokens=max_new_tokens,
                    do_sample=do_sample,
                    temperature=temperature if do_sample else None,
                    top_p=top_p if do_sample else None,
                    num_return_sequences=num_return_sequences,
                    pad_token_id=tokenizer.pad_token_id,
                    eos_token_id=tokenizer.eos_token_id,
                )

            for i in range(len(chunk)):
                mask_i = enc["attention_mask"][i].bool()
                unpadded_prompt = enc["input_ids"][i][mask_i].detach().cpu()
                prompt_len = int(unpadded_prompt.shape[0])
                group: List[Tuple[Any, int, str]] = []
                for j in range(num_return_sequences):
                    seq = gen_ids[i * num_return_sequences + j].detach().cpu()
                    comp = seq[padded_plen:]
                    if tokenizer.pad_token_id is not None:
                        non_pad = (comp != tokenizer.pad_token_id).nonzero(as_tuple=False)
                        if len(non_pad) > 0:
                            comp = comp[: int(non_pad[-1].item()) + 1]
                        else:
                            comp = comp[:0]
                    full_ids = torch.cat([unpadded_prompt, comp], dim=0)
                    text = tokenizer.decode(comp, skip_special_tokens=True)
                    group.append((full_ids, prompt_len, text))
                results.append(group)
    finally:
        tokenizer.padding_side = orig_padding_side

    return results


class HFPolicyBackend:
    """Real HuggingFace + PEFT LoRA policy backend for GPU training."""

    def __init__(
        self,
        model_name: str,
        *,
        lora_r: int = 16,
        lora_alpha: int = 32,
        adapter_path: Optional[str] = None,
        learning_rate: float = 5e-5,
    ):
        import torch

        self.model, self.tokenizer = load_policy_and_tokenizer(
            model_name,
            lora_r=lora_r,
            lora_alpha=lora_alpha,
            adapter_path=adapter_path,
            for_training=True,
        )
        self.optimizer = torch.optim.AdamW(
            [p for p in self.model.parameters() if p.requires_grad],
            lr=learning_rate,
            weight_decay=0.01,
        )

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
        return generate_batch(
            self.model,
            self.tokenizer,
            messages_list,
            num_return_sequences=num_return_sequences,
            max_new_tokens=max_new_tokens,
            temperature=temperature,
            top_p=top_p,
            batch_size=batch_size,
        )

    def grpo_update(
        self,
        train_samples: List[Tuple[Any, int, float, str]],
        *,
        ppo_epochs: int = 1,
        clip_eps: float = 0.2,
        clip_eps_high: float = 0.28,
        kl_coef: float = 0.005,
    ) -> Tuple[int, float, float]:
        import torch

        cached = []
        self.model.eval()
        with torch.no_grad():
            for ids, plen, adv, _ in train_samples:
                if ids.shape[0] <= plen + 1:
                    continue
                ids_dev = ids.to(self.model.device)
                old_lp = _token_logprobs(self.model, ids_dev, plen).detach()
                with self.model.disable_adapter():
                    ref_lp = _token_logprobs(self.model, ids_dev, plen).detach()
                cached.append((ids_dev, plen, old_lp, ref_lp, adv))

        if not cached:
            return 0, 0.0, 0.0

        step_loss = step_kl = 0.0
        self.model.train()
        for _ in range(max(1, ppo_epochs)):
            random.shuffle(cached)
            self.optimizer.zero_grad()
            scale = 1.0 / len(cached)
            ep_loss = ep_kl = 0.0
            for ids_dev, plen, old_lp, ref_lp, adv in cached:
                new_lp = _token_logprobs(self.model, ids_dev, plen)
                loss, kl_val = grpo_clipped_loss(
                    new_lp,
                    old_lp,
                    ref_lp,
                    adv,
                    clip_eps=clip_eps,
                    clip_eps_high=clip_eps_high,
                    kl_coef=kl_coef,
                )
                (loss * scale).backward()
                ep_loss += float(loss.detach().cpu()) * scale
                ep_kl += kl_val * scale
            torch.nn.utils.clip_grad_norm_(self.model.parameters(), 1.0)
            self.optimizer.step()
            self.optimizer.zero_grad()
            step_loss, step_kl = ep_loss, ep_kl
        return len(cached), step_loss, step_kl

    def save(self, path: Path) -> None:
        path.mkdir(parents=True, exist_ok=True)
        self.model.save_pretrained(path)
        self.tokenizer.save_pretrained(path)
