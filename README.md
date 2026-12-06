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

**Nature based model improvement** is a black-and-green, slide-style monitor of
the real Mutate → Select → Survive → Inherit → Evolve flow. Choose either of the
two selected base-model runs (Coder-1.5B or Coder-3B), scrub its first 20 training
steps, and inspect the model's exact task descriptions, reference code, inputs,
solver pass aggregates, training metrics, and checkpoint handoff. The archive
contains 261 saved learnable tasks and 40 step records, not synthetic demo data.

The overview comes first: visible Proposer and Solver contexts share one policy,
and the Learner returns updated weights to both. These are role contexts, not
claims of independently trained models or live GPU processes. **Replay training**
plays the saved steps with synchronized solver pass rate, task memory, KL,
reference preview and inspector; pause/resume and 1×/2×/4× speed work without
starting training. The chart opens on solver pass rate; task memory, KL
divergence and proposer reward are also available. **Evolutionary behavior**
marks saved variation, task-level selection and inherited memory, with jump
links to real records. The palindrome story sits below this overview.

The orange **Interval skills** marker on the Coder-3B monitor opens five task
records in the normal inspector layout: an unsolved merge task, overlap and
sorting subskills, their composition, and a new free-slots task. This is an
authored example, kept separate from the real archive and chart metrics. Its
records and JSON downloads retain `illustrative: true` and `source:
authored-example`, with no real-run provenance link. The visible Illustration
tag is currently hidden at the owner's request; it can be restored with
`ExampleTrace.setIllustrationLabelVisible(true)`.

The featured **One function, three generations** story links directly to three
Coder-3B reference records (steps 7, 15 and 18). Toggle a plain word and a
punctuation case to compare their outputs, checked offline against the original
and comment-shortened code. The Predator attack is explicitly illustrative:
these are hand-picked tasks, not tracked descendants or evidence of causation;
correct palindrome references also exist at steps 1 and 3. Record links are
shareable and open the exact task in the full browser below. The loop judges
attacks against its reference; an attack alone cannot repair a wrong reference.

The original runs did not persist rejected proposals or individual solver
programs. These gaps are shown explicitly. No Predator ran in the selected SPS
runs; that branch exposes only its implementation, never a fabricated trace.
Verified-task counts can include replay. `n_updates` is a count of cached
training sequences, not optimizer steps. The two models were trained
independently, not as generations of one another.

The site has no frontend dependencies or build step. It never executes the
displayed code or launches models. Fonts load from Google Fonts with system
fallbacks. No service worker is registered.

The public Observatory is hosted at
[darwin-observatory.vercel.app](https://darwin-observatory.vercel.app/), without
sign-in. Deploy the static site to **Vercel** from the repository root. Import
the repository with the **Other** framework preset, or
use the Vercel CLI after signing in:

```bash
npx vercel --prod
```

`vercel.json` disables dependency installation and build commands and publishes
only `web/`. `.vercelignore` limits uploads to those static assets and the
hosting configuration. No Python environment, serverless functions, model
weights, or GPU jobs are needed. The UI and archived run records are unchanged;
fragment links such as `/#interval-skills` work on the new host.

Alternatively, deploy the separate **CPU-only** Modal app:

```bash
uv pip install --python .venv/bin/python -e ".[dev,modal]"
.venv/bin/modal deploy modal_observatory.py
```

`modal_observatory.py` serves only the static `web/` assets using Starlette.
It scales to zero, allows at most one 0.25-CPU / 256-MiB container, and never
imports `modal_app.py` or starts its GPU training functions.

`web/runs.json` is a snapshot of the selected runs' `config.json`,
`metrics.jsonl`, and `task_buffer.jsonl` from Account 1's `asp-modal-vol`.
It retains source paths, original task line numbers, and SHA-256 hashes of the
downloaded files. After downloading those three files for each selected run to
`<artifact-root>/<run-name>/`, regenerate it without executing any model code:

```bash
.venv/bin/python -m darwin.run_artifacts <artifact-root> \
  --prompt-source <bundle-root>/asp_modal/sps.py \
  --runs sps_c15base_r1 sps_c3base_r1 --through-step 20
```

`web/outcomes.json` transcribes the selected step-20 evaluations from the supplied
final report: HumanEval completion 40.9 → 63.4 for Coder-1.5B and chat 56.7 → 76.8
for Coder-3B. Modes are labeled, not conflated. The Coder-3B chat/completion and
MBPP significance caveats remain visible in the Evolve inspector. The full
historical leaderboard is retained only as a test fixture, not served publicly.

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
