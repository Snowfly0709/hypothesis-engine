# Integrity invariants

These are **not** style preferences. Each invariant is asserted in code and — where it
gates a batch or a delivery — **independently reproduced by a human coordinator** before
anything proceeds. The engine never trusts its own claim that an invariant holds; the
coordinator re-derives it from the same inputs in a fresh process.

Each invariant below states *what it is* and *why it exists* (the failure mode it blocks).

---

## 1. Disjointness ∅ — confirmatory ∩ dev = ∅

**What.** The confirmatory personas must be provably disjoint from every development /
tuning / calibration draw. Implemented by `personas.sample_disjoint` (draw) and
`engine/disjoint.py::verify_disjoint` (check); the caller asserts the intersection is
empty.

**Why / the lesson.** If a persona the engine tuned on reappears in the confirmatory
batch, the batch is no longer an out-of-sample test — the result is contaminated.

Three things make this invariant real, and all three are required:

- **A distinct seed alone is INSUFFICIENT.** A different random seed changes *which*
  personas are drawn but does nothing to prevent the same id landing in both draws. Two
  independent draws from the same frame collide by chance — in a real 1920-vs-352 draw we
  observed roughly ~13 chance overlaps. This is the trap the invariant exists to close.
- **Explicit dev-exclusion.** The dev/tuning ids must be EXPLICITLY excluded from the
  confirmatory sampling frame *before* the draw, so the intersection is empty **by
  construction**, not by luck. `sample_disjoint` passes `exclude_ids=dev_ids` into the
  deterministic sampler.
- **Coordinator reproduces it.** The empty intersection is independently re-derived by a
  human coordinator from `(source, study, phase, dev_ids)` — a fresh process, same inputs
  — BEFORE any confirmatory batch is released. Never trusted; always reproduced.

## 2. Arm-blind endpoint cut

**What.** The conversion / outcome definition (where the endpoint is "cut") is fixed
**without inspecting arm-specific rates**. Analysis is likewise run arm-blind first, on
the realized net estimand.

**Why.** If you can see how each arm is doing while you choose the endpoint threshold,
you can — even unconsciously — pick the cut that flatters the hypothesis. Blinding the cut
removes that degree of freedom, so the endpoint is not a garden of forking paths.

## 3. Drift-guard — batch == pre-registration, to the byte

**What.** What the batch executes must be **byte-identical** to the frozen
pre-registration (frozen as a git tag). `engine/driftguard.py::assert_matches` raises on
the first diverging field.

**Why.** An adversarially-gated engine is only as trustworthy as the guarantee that the
thing that passed the design gate is the thing that ran. Any silent edit between "gate
PASS + freeze" and "batch executes" — a reworded stimulus, a flipped default, a changed
effect-modifier list — reopens the door to a finding that looks pre-registered but is not.
**One character of divergence must fail the whole run.**

## 4. Binary symmetric recognition / manipulation check — through the harness

**What.** A manipulation / recognition check is administered **after** all
endpoint-determining steps, is **symmetric across arms**, and is run **through the real
harness** — not assumed, not simulated separately. It verifies genuine registration of the
manipulation (e.g. that the subject actually encoded the exposure), not merely that text
was shown.

**Why.** If subjects did not actually register the manipulation, an arm contrast measures
nothing. Running the check through the same harness, symmetrically and after the endpoint,
means the recognition evidence is real and cannot bias the endpoint it follows.

## 5. Reasoning-off subjects — 0 chain-of-thought tokens

**What.** Simulated subjects run on a local, reasoning-by-default model forced to answer
**without** chain-of-thought, so they respond like a survey population. Enforced by
Patch #7 (`reasoning_effort: "none"` injected into `extra_body`; see
`engine/reasoning_off.py`) and verified with `count_think_tags(...)` — the target across
sampled traces is **0**.

**Why.** A survey population answers fast and non-deliberatively; a reasoning model
"thinking" through each item is both the wrong cognitive model AND catastrophically slow
(~2000 tokens / ~25–33 s per item). Only `reasoning_effort: "none"` turns thinking off on
an OpenAI-compatible `/v1` endpoint — `think:false`, `enable_thinking:false`, and a
top-level `reasoning_effort` all fail. Zero `<think>` tags is the proof it stayed off.

## 6. Real citations only

**What.** No fabricated DOIs, references, titles, or numbers — ever. Citations are
verified against an index (reference: Europe PMC) before they appear; no citation appears
until its identifier is checked.

**Why.** A fluent agent will happily invent a plausible reference. A single fabricated
citation destroys the credibility of the whole deliverable and, worse, could mislead a
real pilot. Prohibited by construction.

## 7. sim ≠ real

**What.** Every quantitative output is an **in-silico simulation** result. Simulated
proportions are **never** reported as real-world rates. Only pre-registered
**between-arm contrasts** are interpretable; absolute sim percentages are not.

**Why.** The engine's job is to *prioritise which human pilots to run*, not to estimate
real uptake. Presenting a sim% as a real rate is the headline over-claim the entire design
guards against. The deliverable hands a **scoped, pre-registered question to a human
pilot**, with the integrity trail attached — it is a simulation feeding a pilot, not a
trial.
