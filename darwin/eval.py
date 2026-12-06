"""Held-out coding benchmarks (HumanEval & MBPP-sanitized) for evaluating Darwin checkpoints.

Supports both chat-mode (for Instruct models) and raw completion / 3-shot mode (for Base models).
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List

from darwin.grpo import generate_batch
from darwin.prompts import extract_python_code
from darwin.sandbox import verify_script

_HE_STOPS = ["\ndef ", "\nclass ", "\nif __name__", "\nprint(", "\n#", "\nassert "]

_MBPP_SHOTS = [
    (
        "Write a function to find the shared elements from the given two lists.",
        ["assert set(similar_elements((3, 4, 5, 6),(5, 7, 4, 10))) == set((4, 5))"],
        "def similar_elements(test_tup1, test_tup2):\n    return tuple(set(test_tup1) & set(test_tup2))",
    ),
    (
        "Write a python function to identify non-prime numbers.",
        ["assert is_not_prime(2) == False", "assert is_not_prime(10) == True"],
        "import math\ndef is_not_prime(n):\n    if n < 2:\n        return True\n    for i in range(2, int(math.sqrt(n)) + 1):\n        if n % i == 0:\n            return True\n    return False",
    ),
    (
        "Write a function to find the n largest integers from a given list of numbers, returned in descending order.",
        ["assert heap_queue_largest([25, 35, 22, 85, 14, 65, 75, 22, 58],3)==[85, 75, 65]"],
        "import heapq as hq\ndef heap_queue_largest(nums, n):\n    return hq.nlargest(n, nums)",
    ),
]


def _cut(text: str, stops: List[str]) -> str:
    idx = [text.find(st) for st in stops if st in text]
    return text[: min(idx)] if idx else text


def _mbpp_fewshot_prompt(text: str, tests: List[str]) -> str:
    def block(t: str, ts: List[str], code: str | None = None) -> str:
        b = (
            f"You are an expert Python programmer, and here is your task: {t} "
            "Your code should pass these tests:\n\n" + "\n".join(ts) + "\n[BEGIN]\n"
        )
        return b + (code + "\n[DONE]\n\n" if code is not None else "")

    return "".join(block(*s) for s in _MBPP_SHOTS) + block(text, tests)


def evaluate_humaneval(
    model,
    tokenizer,
    tasks: List[Dict[str, Any]],
    *,
    max_new_tokens: int = 768,
    verify_timeout_s: float = 10.0,
    max_verify_workers: int = 8,
) -> Dict[str, Any]:
    """Greedy Pass@1 on HumanEval (chat-formatted for Instruct models)."""
    t0 = time.time()
    prompts = [
        [
            {"role": "system", "content": "You are an expert Python programmer. Return only clean Python code inside a ```python``` block."},
            {"role": "user", "content": "Complete the following Python function. Return the full function (with imports) in a ```python``` block.\n\n```python\n" + t["prompt"] + "```"},
        ]
        for t in tasks
    ]
    groups = generate_batch(model, tokenizer, prompts, num_return_sequences=1, max_new_tokens=max_new_tokens, temperature=0.0, batch_size=16)
    passed = 0
    per_task = []
    with ThreadPoolExecutor(max_workers=max_verify_workers) as pool:
        futs = []
        for t, grp in zip(tasks, groups):
            code = extract_python_code(grp[0][2])
            if f"def {t['entry_point']}" not in code:
                code = t["prompt"] + code
            full = code + "\n\n" + t["test"] + f"\n\ncheck({t['entry_point']})\n"
            futs.append(pool.submit(verify_script, full, [], [], verify_timeout_s))
        for t, fut in zip(tasks, futs):
            ok = bool(fut.result())
            passed += int(ok)
            per_task.append([t["task_id"], int(ok)])
    total = len(tasks)
    return {"passed": passed, "total": total, "pass_at_1": passed / total if total else 0.0, "elapsed_s": round(time.time() - t0, 2), "per_task": per_task}


def evaluate_humaneval_completion(
    model,
    tokenizer,
    tasks: List[Dict[str, Any]],
    *,
    max_new_tokens: int = 512,
    verify_timeout_s: float = 10.0,
    max_verify_workers: int = 8,
) -> Dict[str, Any]:
    """Raw completion HumanEval for base (non-instruct) models."""
    t0 = time.time()
    groups = generate_batch(model, tokenizer, [t["prompt"] for t in tasks], num_return_sequences=1, max_new_tokens=max_new_tokens, temperature=0.0, batch_size=16)
    passed = 0
    per_task = []
    with ThreadPoolExecutor(max_workers=max_verify_workers) as pool:
        futs = []
        for t, grp in zip(tasks, groups):
            full = t["prompt"] + _cut(grp[0][2], _HE_STOPS) + "\n\n" + t["test"] + f"\n\ncheck({t['entry_point']})\n"
            futs.append(pool.submit(verify_script, full, [], [], verify_timeout_s))
        for t, fut in zip(tasks, futs):
            ok = bool(fut.result())
            passed += int(ok)
            per_task.append([t["task_id"], int(ok)])
    total = len(tasks)
    return {"passed": passed, "total": total, "pass_at_1": passed / total if total else 0.0, "elapsed_s": round(time.time() - t0, 2), "per_task": per_task}


def evaluate_mbpp(
    model,
    tokenizer,
    tasks: List[Dict[str, Any]],
    *,
    max_new_tokens: int = 512,
    verify_timeout_s: float = 6.0,
    max_verify_workers: int = 8,
) -> Dict[str, Any]:
    """Greedy Pass@1 on MBPP-sanitized (chat-formatted for Instruct models)."""
    t0 = time.time()
    prompts = []
    items = []
    for t in tasks:
        prompt_txt = str(t.get("prompt") or t.get("text") or "").strip()
        test_list = list(t.get("test_list") or [])
        if not prompt_txt or not test_list:
            continue
        prompts.append(
            [
                {"role": "system", "content": "You are an expert Python programmer. Return only clean Python code inside a ```python``` block."},
                {
                    "role": "user",
                    "content": (
                        f"Write a Python function to solve the following task:\n\n{prompt_txt}\n\n"
                        f"Your code must pass this test:\n{test_list[0]}\n\n"
                        "Return only the Python code in a ```python``` block."
                    ),
                },
            ]
        )
        items.append(t)

    groups = generate_batch(model, tokenizer, prompts, num_return_sequences=1, max_new_tokens=max_new_tokens, temperature=0.0, batch_size=16)
    passed = 0
    per_task = []
    with ThreadPoolExecutor(max_workers=max_verify_workers) as pool:
        futs = []
        for t, grp in zip(items, groups):
            code = extract_python_code(grp[0][2])
            futs.append(pool.submit(verify_script, code, list(t.get("test_imports") or []), list(t["test_list"]), verify_timeout_s))
        for t, fut in zip(items, futs):
            ok = bool(fut.result())
            passed += int(ok)
            per_task.append([str(t.get("task_id", "")), int(ok)])
    total = len(items)
    return {"passed": passed, "total": total, "pass_at_1": passed / total if total else 0.0, "elapsed_s": round(time.time() - t0, 2), "per_task": per_task}


def evaluate_mbpp_fewshot(
    model,
    tokenizer,
    tasks: List[Dict[str, Any]],
    *,
    max_new_tokens: int = 512,
    verify_timeout_s: float = 6.0,
    max_verify_workers: int = 8,
) -> Dict[str, Any]:
    """3-shot [BEGIN]/[DONE] MBPP-sanitized evaluation for base (non-instruct) models."""
    t0 = time.time()
    items = [t for t in tasks if (t.get("prompt") or t.get("text")) and t.get("test_list")]
    prompts = [_mbpp_fewshot_prompt(str(t.get("prompt") or t.get("text")).strip(), list(t["test_list"])) for t in items]
    groups = generate_batch(model, tokenizer, prompts, num_return_sequences=1, max_new_tokens=max_new_tokens, temperature=0.0, batch_size=16)
    passed = 0
    per_task = []
    with ThreadPoolExecutor(max_workers=max_verify_workers) as pool:
        futs = []
        for t, grp in zip(items, groups):
            code = extract_python_code(_cut(grp[0][2], ["[DONE]", "\nYou are an expert"]))
            futs.append(pool.submit(verify_script, code, list(t.get("test_imports") or []), list(t["test_list"]), verify_timeout_s))
        for t, fut in zip(items, futs):
            ok = bool(fut.result())
            passed += int(ok)
            per_task.append([str(t.get("task_id", "")), int(ok)])
    total = len(items)
    return {"passed": passed, "total": total, "pass_at_1": passed / total if total else 0.0, "elapsed_s": round(time.time() - t0, 2), "per_task": per_task}
