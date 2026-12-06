# Darwin Loop

Execution-verified recursive self-improvement (RSI) for code generation.

```
01 Write  ──▶  02 Check  ──▶  03 Practice  ──▶  04 Learn  ──▶  05 Again
                                  ▲
                                  │
                               Attack
                     (same model, new instance
                       writes attack inputs)
```

## How It Works

One shared LoRA policy plays three roles, verified purely by isolated Python execution (zero human labels, zero benchmark data):

1. **Write (Proposer)** — Invents a new Python exercise, reference implementation, and initial inputs, conditioned on prior tasks in the buffer.
2. **Check (Sandbox)** — Runs the reference implementation on the inputs in an isolated subprocess; discards crashes, timeouts, banned side-effects, non-deterministic outputs, or trivial constant outputs.
3. **Attack (Adversarial Tester)** — A fresh instance of the **same model** writes adversarial edge-case inputs from the task description, signature, and initial inputs. Each attack input is verified against the reference solution and appended to the hidden test suite.
4. **Practice (Solver)** — Solves surviving tasks seeing only the description and a single example assertion, then gets graded on original + attack assertions.
5. **Learn (GRPO)** — Updates the shared LoRA policy with asymmetric-clipped GRPO (DAPO `clip_eps_high=0.28` + KL to base model) across Solver (pass/fail), Proposer (AZR learnability `1 - solve_rate` for `0 < solve_rate < 1`), and Attacker (fraction of original-passing solvers caught by attack inputs).
6. **Again (Generations)** — Learnable tasks (with their verified attack inputs) persist to `task_buffer.jsonl`. Each generation's trained checkpoint and buffer seed the next generation.

## Quickstart

### Interactive observatory (zero GPU)

```bash
python -m http.server 8080 --bind 0.0.0.0 --directory web
```

Open the server in a browser to explore the loop, inspect each model-role context,
scrub the replay, compare attack vs. no-attack, and inspect persisted tasks across
three generations. The site has no frontend dependencies or build step.

The checked-in `web/demo.json` contains **real CPU sandbox results from the
deterministic `DryRunBackend`**, not live model inference, trained weights, or
evidence of improving benchmark performance. GRPO updates are mocked. The same
exercise repeats by design. The UI never launches GPU jobs or executes visitor
code. All assets are served locally, with no third-party requests.

To regenerate the recorded data after changing the loop:

```bash
uv venv
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m darwin.observatory
```

Serve the `web/` directory on any static host. When deployed as a Devin App,
the stable URL is organization-visible behind Devin sign-in and remains
available while its managing session is retained (visits wake a sleeping session;
archiving it takes the app offline). No service worker is registered.

For a public URL without Devin sign-in, deploy the separate **CPU-only** Modal app:

```bash
uv pip install --python .venv/bin/python -e ".[dev,modal]"
.venv/bin/modal deploy modal_observatory.py
```

`modal_observatory.py` serves only the static `web/` assets using Starlette.
It scales to zero, allows at most one 0.25-CPU / 256-MiB container, and never
imports `modal_app.py` or starts its GPU training functions. The landing page
shows the supplied overnight SPS / ASP leaderboard, with matching base-model
comparisons, both seeds, and explicit post-hoc peak caveats. The older scripted
CPU replay remains at `/replay.html`, separate from the measured results.

`web/leaderboard.md` is the supplied source; `web/results.json` contains its 60
unique evaluations (duplicate checkpoint rows removed). Refresh it with:

```bash
.venv/bin/python -m darwin.leaderboard web/leaderboard.md
```

The attacker example is hand-written, not a model artifact from the overnight
runs. It is available in `darwin/attacker_example.py` and as a downloadable copy
at `web/attacker_example.py`; run `.venv/bin/python -m darwin.attacker_example`
to reproduce its two counterexamples. The page does not execute any code.

### Local zero-GPU smoke test & unit tests

```bash
uv pip install -e ".[dev]"
pytest -v
darwin dry-run --generations 2 --steps 2
```

### Modal GPU training (1x H100)

```bash
# Single generation
modal run --detach modal_app.py::train_gen \
  --model-name Qwen/Qwen2.5-Coder-1.5B-Instruct \
  --run-name darwin_1p5b_g1 \
  --num-steps 40

# Multi-generation RSI chain (3 generations)
modal run --detach modal_app.py::train_rsi \
  --model-name Qwen/Qwen2.5-Coder-1.5B-Instruct \
  --run-name darwin_1p5b_rsi \
  --generations 3 \
  --num-steps 40

# Ablation without Attack step (plain SPS baseline)
modal run --detach modal_app.py::train_gen \
  --run-name sps_1p5b_g1 \
  --no-enable-attack
```

### Held-out evaluation (HumanEval + MBPP-sanitized)

```bash
# Instruct model
modal run --detach modal_app.py::eval_benchmark \
  --model-name Qwen/Qwen2.5-Coder-1.5B-Instruct \
  --adapter-path /vol/runs/darwin_1p5b_g1/final \
  --split humaneval_full,mbpp_full \
  --tag darwin_1p5b_g1

# Base (non-instruct) model: use raw completion / 3-shot splits
modal run --detach modal_app.py::eval_benchmark \
  --model-name Qwen/Qwen2.5-Coder-3B \
  --adapter-path /vol/runs/darwin_3b_g1/final \
  --split humaneval_cmpl_full,mbpp_fewshot_full \
  --tag darwin_3b_g1
```

## Repo Layout

- `darwin/config.py` — `DarwinConfig` dataclass
- `darwin/prompts.py` — Proposer, Attacker, and Solver prompts + parsers
- `darwin/sandbox.py` — Isolated subprocess verifier and grader
- `darwin/grpo.py` — LoRA policy loader, batched generation, rewards, GRPO loss
- `darwin/loop.py` — `run_generation` and `run_rsi_generations`
- `darwin/eval.py` — Held-out HumanEval & MBPP-sanitized evaluators
- `darwin/cli.py` — Local CLI (`darwin dry-run`, `darwin train`)
- `modal_app.py` — Modal H100 training & evaluation entry points
- `tests/test_darwin.py` — Fast CPU unit & end-to-end tests
