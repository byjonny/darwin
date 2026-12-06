"""Isolated subprocess execution sandbox for Darwin Loop verification and grading."""

from __future__ import annotations

import ast
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

_EXEC_RUNNER = r"""
import copy, json, sys

payload = json.load(open(sys.argv[1], encoding="utf-8"))
ns = {"__name__": "__darwin_sandbox__"}
out = {"ok": False, "outputs": [], "valid_mask": [], "error": ""}
try:
    exec(compile(payload["code"], "<ref>", "exec"), ns)
    fn = ns[payload["fn"]]
    per_input = bool(payload.get("per_input", False))
    outs = []
    mask = []
    for inp in payload["inputs"]:
        try:
            args = eval(inp, {})
            if not isinstance(args, tuple):
                args = (args,)
            r1 = fn(*copy.deepcopy(args))
            r2 = fn(*copy.deepcopy(args))
            s1, s2 = repr(r1), repr(r2)
            if s1 != s2 or len(s1) > 400 or eval(s1, {}) != r1:
                raise ValueError("non-deterministic or non-literal output")
            outs.append(s1)
            mask.append(True)
        except BaseException:
            if not per_input:
                raise
            outs.append("")
            mask.append(False)
    out["ok"] = True
    out["outputs"] = outs
    out["valid_mask"] = mask
except BaseException as e:
    out["error"] = f"{type(e).__name__}: {e}"[:300]

print(json.dumps(out))
"""

_GRADE_RUNNER = r"""
import json, sys

payload = json.load(open(sys.argv[1], encoding="utf-8"))
code = payload["code"]
orig_asserts = payload["orig_asserts"]
attack_asserts = payload["attack_asserts"]

res = {
    "orig_passed": False,
    "attack_passed": False,
    "all_passed": False,
    "orig_count": 0,
    "attack_count": 0,
    "error": "",
}
ns = {"__name__": "__darwin_grade__"}
try:
    exec(compile(code, "<candidate>", "exec"), ns)
except BaseException as e:
    res["error"] = f"{type(e).__name__}: {e}"[:300]
    print(json.dumps(res))
    sys.exit(0)

orig_ok = 0
for a in orig_asserts:
    try:
        exec(compile(a, "<orig_assert>", "exec"), ns)
        orig_ok += 1
    except BaseException as e:
        if not res["error"]:
            res["error"] = f"{type(e).__name__}: {e}"[:300]

attack_ok = 0
for a in attack_asserts:
    try:
        exec(compile(a, "<attack_assert>", "exec"), ns)
        attack_ok += 1
    except BaseException as e:
        if not res["error"]:
            res["error"] = f"{type(e).__name__}: {e}"[:300]

res["orig_count"] = orig_ok
res["attack_count"] = attack_ok
res["orig_passed"] = (orig_ok == len(orig_asserts)) and len(orig_asserts) > 0
res["attack_passed"] = (attack_ok == len(attack_asserts))
res["all_passed"] = res["orig_passed"] and res["attack_passed"]
print(json.dumps(res))
"""


@dataclass
class GradeResult:
    orig_passed: bool = False
    attack_passed: bool = False
    all_passed: bool = False
    orig_count: int = 0
    attack_count: int = 0
    error: str = ""


def _run_json_subprocess(script: str, payload: Dict[str, Any], timeout_s: float) -> Optional[Dict[str, Any]]:
    with tempfile.TemporaryDirectory(prefix="darwin_sbx_") as td:
        p = Path(td) / "payload.json"
        p.write_text(json.dumps(payload), encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-c", script, str(p)],
                cwd=td,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            lines = (proc.stdout or "").strip().splitlines()
            if not lines:
                return None
            return json.loads(lines[-1])
        except Exception:
            return None


def execute_reference(prop: Dict[str, Any], timeout_s: float = 4.0) -> Optional[List[str]]:
    """Step 02 (Check): Run reference implementation on all proposed inputs in isolation."""
    res = _run_json_subprocess(
        _EXEC_RUNNER,
        {"code": prop["code"], "fn": prop["fn"], "inputs": prop["inputs"], "per_input": False},
        timeout_s=timeout_s,
    )
    if not res or not res.get("ok"):
        return None
    outs: List[str] = res["outputs"]
    if len(set(outs)) < 2 or any(len(o) > 400 for o in outs):
        return None
    return outs


def verify_attack_inputs(
    prop: Dict[str, Any],
    candidate_inputs: List[str],
    timeout_s: float = 4.0,
) -> Tuple[List[str], List[str]]:
    """Verify candidate attack inputs against the reference solution; keep only valid deterministic ones."""
    if not candidate_inputs:
        return [], []
    res = _run_json_subprocess(
        _EXEC_RUNNER,
        {"code": prop["code"], "fn": prop["fn"], "inputs": candidate_inputs, "per_input": True},
        timeout_s=timeout_s,
    )
    if not res or not res.get("ok"):
        return [], []
    valid_inputs: List[str] = []
    valid_outputs: List[str] = []
    for inp, out, ok in zip(candidate_inputs, res["outputs"], res["valid_mask"]):
        if ok and out:
            valid_inputs.append(inp)
            valid_outputs.append(out)
    return valid_inputs, valid_outputs


def make_asserts(fn_name: str, inputs: List[str], outputs: List[str]) -> List[str]:
    """Turn verified (input_literal, repr_output) pairs into executable Python assert statements."""
    asserts: List[str] = []
    for inp, out in zip(inputs, outputs):
        args = ast.literal_eval(inp)
        # Reject overflowed float literals (e.g. 1e309 -> inf) whose repr is not a Python literal
        ast.literal_eval(repr(args))
        if isinstance(args, tuple):
            call_args = ", ".join(repr(a) for a in args)
        else:
            call_args = repr(args)
        asserts.append(f"assert {fn_name}({call_args}) == {out}")
    return asserts


def grade_solution(
    code: str,
    orig_asserts: List[str],
    attack_asserts: Optional[List[str]] = None,
    timeout_s: float = 4.0,
) -> GradeResult:
    """Step 03 (Practice): Grade a solver candidate against original + attack assertions."""
    if not code or not code.strip():
        return GradeResult(error="empty code")
    atk = attack_asserts or []
    res = _run_json_subprocess(
        _GRADE_RUNNER,
        {
            "code": code,
            "orig_asserts": orig_asserts,
            "attack_asserts": atk,
        },
        timeout_s=timeout_s,
    )
    if not res:
        if atk:
            orig_res = _run_json_subprocess(
                _GRADE_RUNNER,
                {"code": code, "orig_asserts": orig_asserts, "attack_asserts": []},
                timeout_s=timeout_s,
            )
            if orig_res and orig_res.get("orig_passed"):
                return GradeResult(
                    orig_passed=True,
                    attack_passed=False,
                    all_passed=False,
                    orig_count=int(orig_res.get("orig_count", 0)),
                    attack_count=0,
                    error="timeout on attack assertions",
                )
        return GradeResult(error="timeout or sandbox failure")
    return GradeResult(
        orig_passed=bool(res.get("orig_passed", False)),
        attack_passed=bool(res.get("attack_passed", False)),
        all_passed=bool(res.get("all_passed", False)),
        orig_count=int(res.get("orig_count", 0)),
        attack_count=int(res.get("attack_count", 0)),
        error=str(res.get("error", "")),
    )


def verify_script(code: str, test_imports: List[str], test_list: List[str], timeout_s: float = 6.0) -> bool:
    """Run a standalone Python test script (used for HumanEval / MBPP evaluation)."""
    import secrets

    if not code or not code.strip():
        return False
    sentinel = f"__DARWIN_PASS_{secrets.token_hex(8)}__"
    script = (
        "\n".join(test_imports)
        + "\n\n"
        + code
        + "\n\n"
        + "\n".join(test_list)
        + f"\nprint('\\n' + {sentinel!r})\n"
    )
    try:
        with tempfile.TemporaryDirectory(prefix="darwin_eval_") as td:
            p = Path(td) / "test_eval.py"
            p.write_text(script, encoding="utf-8")
            proc = subprocess.run(
                [sys.executable, str(p)],
                cwd=td,
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            lines = (proc.stdout or "").strip().splitlines()
            return proc.returncode == 0 and bool(lines) and lines[-1].strip() == sentinel
    except Exception:
        return False
