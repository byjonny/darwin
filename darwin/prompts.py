"""Prompts and parsers for the three Darwin Loop roles: Proposer, Attacker, Solver."""

from __future__ import annotations

import ast
import re
from typing import Any, Dict, List, Optional

SEED_TASKS: List[Dict[str, Any]] = [
    {
        "description": "Write a function to return the sum of the squares of the even numbers in a list.",
        "code": "def sum_even_squares(nums):\n    return sum(x * x for x in nums if x % 2 == 0)",
        "inputs": ["[1, 2, 3, 4]", "[]", "[5, 7]", "[-2, 0, 6]"],
    },
    {
        "description": "Write a function to check whether a string reads the same forwards and backwards, ignoring case.",
        "code": "def is_pal(s):\n    t = s.lower()\n    return t == t[::-1]",
        "inputs": ["'Abba'", "'abc'", "''", "'Racecar'"],
    },
    {
        "description": "Write a function that returns the run-length encoding of a string as a list of [char, count] pairs.",
        "code": (
            "def rle(s):\n"
            "    out = []\n"
            "    for ch in s:\n"
            "        if out and out[-1][0] == ch:\n"
            "            out[-1][1] += 1\n"
            "        else:\n"
            "            out.append([ch, 1])\n"
            "    return out"
        ),
        "inputs": ["'aaab'", "''", "'abc'", "'zzzzz'"],
    },
]

CODE_BLOCK_RE = re.compile(r"```(?:python|py)?\s*\n(.*?)```", re.DOTALL | re.IGNORECASE)
_SECTION_RE = re.compile(
    r"###\s*(Task|Code|Inputs)\s*\n(.*?)(?=###\s*(?:Task|Code|Inputs)\s*\n|\Z)",
    re.DOTALL | re.IGNORECASE,
)

BANNED_CODE_TOKENS = (
    "import random",
    "from random",
    "random.",
    "input(",
    "open(",
    "print(",
    "time.",
    "os.",
    "sys.",
    "subprocess",
    "socket",
    "urllib",
    "http.",
    "__import__",
    "eval(",
    "exec(",
)


def extract_python_code(text: str) -> str:
    """Extract the last fenced Python code block, or fall back to raw text."""
    if not text:
        return ""
    matches = CODE_BLOCK_RE.findall(text)
    if matches:
        return matches[-1].strip()
    return text.strip()


def format_task_example(task: Dict[str, Any]) -> str:
    return (
        f"### Task\n{task['description']}\n"
        f"### Code\n```python\n{task['code']}\n```\n"
        "### Inputs\n```python\n" + "\n".join(task["inputs"]) + "\n```"
    )


def build_proposer_messages(refs: List[Dict[str, Any]]) -> List[dict]:
    """Step 01 (Write): Invent a new self-contained Python exercise + reference solution + inputs."""
    examples = "\n\n".join(format_task_example(t) for t in refs)
    user = f"""You design Python programming exercises for training a coding assistant.

Here are some previously designed exercises:

{examples}

Design ONE new exercise that is clearly different from the ones above (new topic, new logic).
Make it challenging but solvable from the description alone: precise about edge cases and the exact return format.
Requirements:
- One self-contained top-level function (standard library only, no randomness, no I/O, no printing).
- 5 to 8 inputs, one per line, each a Python literal for the argument (use a tuple for multiple arguments).
- Inputs must cover edge cases and produce varied outputs.

Answer in exactly this format:
### Task
<one-paragraph description starting with "Write a function">
### Code
```python
<reference implementation>
```
### Inputs
```python
<one input per line>
```"""
    return [{"role": "user", "content": user}]


def build_attacker_messages(
    description: str,
    fn_signature: str,
    existing_inputs: List[str],
    num_inputs: int = 4,
) -> List[dict]:
    """Attack step: Fresh instance of the same model writes adversarial edge-case inputs."""
    existing_block = "\n".join(existing_inputs)
    user = f"""You are an adversarial test engineer writing tricky attack inputs to break buggy Python solutions.

Task description:
{description}

Function signature:
```python
{fn_signature}
```

Existing test inputs:
```python
{existing_block}
```

Write {num_inputs} NEW adversarial test inputs that satisfy the task specification and expose subtle bugs (edge cases, empty/singleton inputs, negatives, zeros, duplicates, boundary conditions, ordering/tie-breaks).
Requirements:
- Each line must be a valid Python literal for the function argument(s) (use a tuple for multiple arguments, matching the existing inputs' format).
- Do NOT repeat any existing input.
- Do NOT include invalid types that violate the specification.

Return ONLY the new inputs inside a single ```python``` block, one input per line."""
    return [{"role": "user", "content": user}]


def build_solver_messages(description: str, first_assert: str) -> List[dict]:
    """Step 03 (Practice): Solve a surviving task from its description and one example test."""
    return [
        {
            "role": "system",
            "content": "You are an expert Python programmer. Return only clean Python code inside a ```python``` block.",
        },
        {
            "role": "user",
            "content": (
                f"Write a Python function to solve the following task:\n\n{description}\n\n"
                f"Your code must pass this test:\n{first_assert}\n\n"
                "Return only the Python code in a ```python``` block."
            ),
        },
    ]


def extract_function_signature(code: str, fn_name: str) -> str:
    """Return the `def fn_name(...):` line for a parsed function."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return f"def {fn_name}(...):"
    lines = code.splitlines()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == fn_name:
            start = node.lineno - 1
            for i in range(start, min(len(lines), start + 5)):
                if lines[i].rstrip().endswith(":"):
                    return "\n".join(lines[start : i + 1])
            return lines[start]
    return f"def {fn_name}(...):"


def parse_proposal(text: str) -> Optional[Dict[str, Any]]:
    """Parse a Proposer completion into {description, code, inputs, fn, signature}."""
    secs = {m.group(1).lower(): m.group(2).strip() for m in _SECTION_RE.finditer(text or "")}
    if not {"task", "code", "inputs"} <= set(secs):
        return None
    desc = secs["task"].strip()
    code = extract_python_code(secs["code"])
    inputs_txt = extract_python_code(secs["inputs"])
    inputs = [ln.strip() for ln in inputs_txt.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if len(desc) < 20 or len(desc) > 1500 or not code or not (3 <= len(inputs) <= 10):
        return None
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    fns = [n.name for n in tree.body if isinstance(n, ast.FunctionDef)]
    if len(fns) < 1:
        return None
    if any(tok in code for tok in BANNED_CODE_TOKENS):
        return None
    for inp in inputs:
        try:
            ast.literal_eval(inp)
        except Exception:
            return None
    fn = fns[-1]
    return {
        "description": desc,
        "code": code,
        "inputs": inputs,
        "fn": fn,
        "signature": extract_function_signature(code, fn),
    }


def parse_attack_inputs(text: str, existing_inputs: List[str], max_inputs: int = 6) -> List[str]:
    """Parse an Attacker completion into deduplicated Python-literal inputs."""
    raw = extract_python_code(text)
    if not raw:
        return []
    seen = set()
    for inp in existing_inputs:
        try:
            seen.add(repr(ast.literal_eval(inp)))
        except Exception:
            seen.add(inp.strip())

    out: List[str] = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith("assert "):
            continue
        # Strip optional leading bullet/numbering like "- " or "1. "
        s = re.sub(r"^(?:[-*]|\d+[.)])\s+", "", s).strip()
        try:
            val = ast.literal_eval(s)
        except Exception:
            continue
        key = repr(val)
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= max_inputs:
            break
    return out
