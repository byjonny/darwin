"""Darwin Loop: Execution-verified recursive self-improvement.

Stages per step:
  01 Write    — Proposer invents an exercise + reference solution + initial inputs.
  02 Check    — Sandbox executes the reference on the inputs; discards failures.
  Attack      — Fresh instance of the same model writes adversarial attack inputs;
                sandbox verifies each attack input against the reference.
  03 Practice — Solver solves surviving tasks (seeing only description + 1 test)
                and is graded on original + attack tests.
  04 Learn    — Joint GRPO update on Solver, Proposer, and Attacker advantages.
  05 Again    — Learnable tasks persist to the task buffer; trained checkpoint
                and buffer seed the next generation.
"""

from __future__ import annotations

import ast
import json
import random
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from darwin.config import DarwinConfig
from darwin.grpo import HFPolicyBackend, attacker_reward, group_normalize, proposer_reward
from darwin.prompts import (
    SEED_TASKS,
    build_attacker_messages,
    build_proposer_messages,
    build_solver_messages,
    extract_function_signature,
    extract_python_code,
    parse_attack_inputs,
    parse_proposal,
)
from darwin.sandbox import (
    GradeResult,
    execute_reference,
    grade_solution,
    make_asserts,
    verify_attack_inputs,
)


def run_generation(
    cfg: DarwinConfig,
    backend: Optional[Any] = None,
) -> Dict[str, Any]:
    """Run one generation of the Darwin Loop (steps 01..05)."""
    random.seed(cfg.seed)
    np.random.seed(cfg.seed)
    try:
        import torch

        torch.manual_seed(cfg.seed)
    except ImportError:
        pass

    out_dir = Path(cfg.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cfg.to_json(out_dir / "config.json")

    if backend is None:
        backend = HFPolicyBackend(
            cfg.model_name,
            lora_r=cfg.lora_r,
            lora_alpha=cfg.lora_alpha,
            adapter_path=cfg.init_adapter or None,
            learning_rate=cfg.learning_rate,
        )

    inherited: List[Dict[str, Any]] = []
    if cfg.init_buffer and Path(cfg.init_buffer).exists():
        for line in Path(cfg.init_buffer).read_text(encoding="utf-8").splitlines():
            if line.strip():
                inherited.append(json.loads(line))
    buffer: List[Dict[str, Any]] = [dict(t) for t in SEED_TASKS] + inherited
    buffer_path = out_dir / "task_buffer.jsonl"
    metrics_path = out_dir / "metrics.jsonl"
    with open(buffer_path, "w", encoding="utf-8") as f:
        for rec in inherited:
            f.write(json.dumps(rec) + "\n")
    metrics_path.write_text("", encoding="utf-8")
    pool = ThreadPoolExecutor(max_workers=cfg.max_workers)
    history: List[Dict[str, Any]] = []

    try:
        for step in range(1, cfg.num_steps + 1):
            t0 = time.time()

            # ── 01 Write: Proposer invents exercises + reference solutions + inputs ──
            prop_msgs = [
                build_proposer_messages(random.sample(buffer, k=min(cfg.ref_examples, len(buffer))))
                for _ in range(cfg.proposals_per_step)
            ]
            prop_groups = backend.generate(
                prop_msgs,
                num_return_sequences=cfg.samples_per_proposal,
                max_new_tokens=cfg.max_new_tokens,
                temperature=cfg.temperature,
                top_p=cfg.top_p,
                batch_size=cfg.gen_batch_size,
                role="proposer",
            )

            # ── 02 Check: Parse & execute reference in isolated sandbox; discard failures ──
            flat_props = [
                (gi, si, txt)
                for gi, grp in enumerate(prop_groups)
                for si, (_, _, txt) in enumerate(grp)
            ]
            parsed = [parse_proposal(txt) for _, _, txt in flat_props]
            ref_outs = list(pool.map(lambda p: execute_reference(p, cfg.exec_timeout_s) if p else None, parsed))

            # Each surviving task: (gi, si, prop, orig_asserts)
            tasks: List[Tuple[int, int, Dict[str, Any], List[str]]] = []
            for (gi, si, _), prop, outs in zip(flat_props, parsed, ref_outs):
                if prop is None or outs is None:
                    continue
                try:
                    orig_asserts = make_asserts(prop["fn"], prop["inputs"], outs)
                except Exception:
                    continue
                tasks.append((gi, si, prop, orig_asserts))

            # Optional replay of previously discovered learnable tasks
            replay_src = [b for b in buffer if "solve_rate" in b]
            if cfg.replay_per_step > 0 and replay_src:
                picks = random.sample(replay_src, k=min(cfg.replay_per_step, len(replay_src)))
                rprops = []
                for b in picks:
                    try:
                        fns = [n.name for n in ast.parse(b["code"]).body if isinstance(n, ast.FunctionDef)]
                    except SyntaxError:
                        continue
                    if fns:
                        fn = fns[-1]
                        rprops.append({**b, "fn": fn, "signature": extract_function_signature(b["code"], fn)})
                routs = list(pool.map(lambda p: execute_reference(p, cfg.exec_timeout_s), rprops))
                for ri, (rp, ro) in enumerate(zip(rprops, routs)):
                    if ro is not None:
                        try:
                            tasks.append((-1, ri, rp, make_asserts(rp["fn"], rp["inputs"], ro)))
                        except Exception:
                            pass

            # ── Attack: Same model, new instance writes adversarial inputs per survivor ──
            attack_groups: List[List[Tuple[Any, int, str]]] = []
            # Per task: merged verified attack inputs + assertions, and per-attack-sample valid count
            task_attack_inputs: List[List[str]] = [[] for _ in tasks]
            task_attack_asserts: List[List[str]] = [[] for _ in tasks]
            attack_sample_valid_counts: List[List[int]] = [[] for _ in tasks]
            attack_sample_asserts: List[List[List[str]]] = [[] for _ in tasks]

            if cfg.enable_attack and cfg.attacks_per_task > 0 and tasks:
                attack_msgs = [
                    build_attacker_messages(
                        prop["description"],
                        prop["signature"],
                        prop["inputs"],
                        num_inputs=min(4, cfg.max_attack_inputs_per_task),
                    )
                    for _, _, prop, _ in tasks
                ]
                attack_groups = backend.generate(
                    attack_msgs,
                    num_return_sequences=cfg.attacks_per_task,
                    max_new_tokens=cfg.attack_max_new_tokens,
                    temperature=cfg.temperature,
                    top_p=cfg.top_p,
                    batch_size=cfg.gen_batch_size,
                    role="attacker",
                )
                verify_jobs = []
                for ti, ((_, _, prop, _), agrp) in enumerate(zip(tasks, attack_groups)):
                    for ai, (_, _, atxt) in enumerate(agrp):
                        cand = parse_attack_inputs(
                            atxt, prop["inputs"], max_inputs=cfg.max_attack_inputs_per_task
                        )
                        verify_jobs.append((ti, ai, prop, cand))

                verified = list(
                    pool.map(
                        lambda j: verify_attack_inputs(j[2], j[3], cfg.exec_timeout_s),
                        verify_jobs,
                    )
                )

                seen_per_task: List[set] = [set() for _ in tasks]
                for (ti, ai, prop, _), (v_inps, v_outs) in zip(verify_jobs, verified):
                    try:
                        a_asserts = make_asserts(prop["fn"], v_inps, v_outs) if v_inps else []
                    except Exception:
                        v_inps, a_asserts = [], []
                    attack_sample_valid_counts[ti].append(len(v_inps))
                    attack_sample_asserts[ti].append(a_asserts)
                    for inp, asrt in zip(v_inps, a_asserts):
                        try:
                            canon_key = repr(ast.literal_eval(inp))
                        except Exception:
                            canon_key = inp.strip()
                        if canon_key not in seen_per_task[ti] and len(task_attack_inputs[ti]) < cfg.max_attack_inputs_per_task:
                            seen_per_task[ti].add(canon_key)
                            task_attack_inputs[ti].append(inp)
                            task_attack_asserts[ti].append(asrt)

            # ── 03 Practice: Solver solves surviving tasks & is graded on orig + attack tests ──
            solver_msgs = [build_solver_messages(prop["description"], orig_a[0]) for _, _, prop, orig_a in tasks]
            solve_groups = backend.generate(
                solver_msgs,
                num_return_sequences=cfg.solves_per_task,
                max_new_tokens=cfg.max_new_tokens,
                temperature=cfg.temperature,
                top_p=cfg.top_p,
                batch_size=cfg.gen_batch_size,
                role="solver",
            )

            grade_jobs = []
            for ti, ((_, _, _, orig_a), sgrp) in enumerate(zip(tasks, solve_groups)):
                atk_a = task_attack_asserts[ti]
                for _, _, stxt in sgrp:
                    grade_jobs.append((extract_python_code(stxt), orig_a, atk_a))

            grades: List[GradeResult] = list(
                pool.map(lambda j: grade_solution(j[0], j[1], j[2], cfg.exec_timeout_s), grade_jobs)
            )

            # ── 04 Learn: Compute role rewards, GRPO advantages, and update shared LoRA policy ──
            train_samples: List[Tuple[Any, int, float, str]] = []
            solve_rate: Dict[Tuple[int, int], float] = {}
            cur = 0
            n_orig_pass = 0
            n_full_pass = 0
            n_attack_caught = 0
            attack_rewards_all: List[float] = []

            for ti, ((gi, si, prop, orig_a), sgrp) in enumerate(zip(tasks, solve_groups)):
                task_grades = grades[cur : cur + len(sgrp)]
                cur += len(sgrp)

                rs = [1.0 if g.all_passed else 0.0 for g in task_grades]
                orig_hits = sum(1 for g in task_grades if g.orig_passed)
                full_hits = sum(1 for g in task_grades if g.all_passed)
                caught = sum(1 for g in task_grades if g.orig_passed and not g.attack_passed)

                n_orig_pass += orig_hits
                n_full_pass += full_hits
                n_attack_caught += caught

                sr = float(np.mean(rs)) if rs else 0.0
                solve_rate[(gi, si)] = sr

                # Solver GRPO samples
                for (ids, plen, _), adv in zip(sgrp, group_normalize(rs)):
                    if abs(adv) > 1e-6:
                        train_samples.append((ids, plen, adv, "solver"))

                # Attacker GRPO samples (score each attack completion against the task's solvers)
                if cfg.enable_attack and cfg.train_attacker and ti < len(attack_groups):
                    agrp = attack_groups[ti]
                    atk_rs: List[float] = []
                    for ai in range(len(agrp)):
                        n_valid = attack_sample_valid_counts[ti][ai]
                        if n_valid <= 0:
                            atk_rs.append(-1.0)
                            continue
                        # Check how many original-passing solvers this specific attack sample caught
                        if len(agrp) == 1:
                            ai_caught = caught
                        else:
                            ai_asserts = attack_sample_asserts[ti][ai]
                            ai_caught = 0
                            for (_, _, stxt), g in zip(sgrp, task_grades):
                                if g.orig_passed and ai_asserts:
                                    sub_g = grade_solution(
                                        extract_python_code(stxt), orig_a[:1], ai_asserts, cfg.exec_timeout_s
                                    )
                                    if not sub_g.attack_passed:
                                        ai_caught += 1
                        atk_rs.append(attacker_reward(n_valid, orig_hits, ai_caught))
                    attack_rewards_all.extend(atk_rs)
                    for (ids, plen, _), adv in zip(agrp, group_normalize(atk_rs)):
                        if abs(adv) > 1e-6:
                            train_samples.append((ids, plen, adv, "attacker"))

                # ── 05 Again: Persist learnable survivors (with verified attack inputs) to buffer ──
                if gi >= 0 and 0.0 < sr < 1.0:
                    rec = {
                        "description": prop["description"],
                        "code": prop["code"],
                        "inputs": prop["inputs"] + task_attack_inputs[ti],
                        "attack_inputs": task_attack_inputs[ti],
                        "step": step,
                        "solve_rate": sr,
                    }
                    buffer.append(rec)
                    with open(buffer_path, "a", encoding="utf-8") as f:
                        f.write(json.dumps(rec) + "\n")

            # Proposer GRPO samples
            prop_rewards_all: List[float] = []
            if cfg.train_proposer:
                for gi, grp in enumerate(prop_groups):
                    rewards = [proposer_reward(solve_rate.get((gi, si))) for si in range(len(grp))]
                    prop_rewards_all.extend(rewards)
                    for (ids, plen, _), adv in zip(grp, group_normalize(rewards)):
                        if abs(adv) > 1e-6:
                            train_samples.append((ids, plen, adv, "proposer"))

            n_updates, step_loss, step_kl = backend.grpo_update(
                train_samples,
                ppo_epochs=cfg.ppo_epochs,
                clip_eps=cfg.clip_eps,
                clip_eps_high=cfg.clip_eps_high,
                kl_coef=cfg.kl_coef,
            )

            total_attack_inps = sum(len(x) for x in task_attack_inputs)
            record = {
                "step": step,
                "proposals": len(flat_props),
                "valid_tasks": len(tasks),
                "valid_task_rate": round(len(tasks) / max(1, len(flat_props)), 4),
                "attack_inputs_verified": total_attack_inps,
                "solver_orig_pass_rate": round(n_orig_pass / max(1, len(grade_jobs)), 4),
                "solver_pass_rate": round(n_full_pass / max(1, len(grade_jobs)), 4),
                "attack_caught_solvers": n_attack_caught,
                "learnable_tasks": sum(1 for v in solve_rate.values() if 0.0 < v < 1.0),
                "prop_reward_mean": round(float(np.mean(prop_rewards_all)), 4) if prop_rewards_all else None,
                "attack_reward_mean": round(float(np.mean(attack_rewards_all)), 4) if attack_rewards_all else None,
                "buffer_size": len(buffer),
                "n_updates": n_updates,
                "loss": round(step_loss, 5),
                "kl": round(step_kl, 5),
                "elapsed_s": round(time.time() - t0, 2),
            }
            history.append(record)
            with open(metrics_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
            print(f"[Darwin step {step}/{cfg.num_steps}] {json.dumps(record)}", flush=True)

            if cfg.save_every > 0 and (step % cfg.save_every == 0 or step == cfg.num_steps):
                backend.save(out_dir / f"checkpoint-{step}")
    finally:
        pool.shutdown(wait=False)

    final_dir = out_dir / "final"
    backend.save(final_dir)
    return {
        "final_checkpoint": str(final_dir),
        "buffer_path": str(buffer_path),
        "metrics_path": str(metrics_path),
        "steps": len(history),
        "last_record": history[-1] if history else None,
    }


def run_rsi_generations(
    base_cfg: DarwinConfig,
    num_generations: int = 3,
    backend_factory: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """Step 05 (Again): Chain multiple RSI generations where each trained model writes the next."""
    root = Path(base_cfg.output_dir)
    adapter = base_cfg.init_adapter
    buf = base_cfg.init_buffer
    summaries: List[Dict[str, Any]] = []

    for gen in range(1, num_generations + 1):
        gen_cfg = replace(
            base_cfg,
            init_adapter=adapter,
            init_buffer=buf,
            output_dir=str(root / f"gen_{gen}"),
            seed=base_cfg.seed + gen - 1,
        )
        backend = backend_factory(gen_cfg) if backend_factory is not None else None
        summary = run_generation(gen_cfg, backend=backend)
        summary["generation"] = gen
        summaries.append(summary)
        adapter = summary["final_checkpoint"]
        if Path(summary["buffer_path"]).exists():
            buf = summary["buffer_path"]

    (root / "generations_summary.json").write_text(json.dumps(summaries, indent=2) + "\n", encoding="utf-8")
    return summaries
