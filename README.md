# hypothesis-engine

**An adversarially-gated LLM-agent hypothesis engine for population-health research —
the reusable, standalone core.**

This repository packages the parts of the AgentSociety² *adversarially-gated hypothesis
engine* that are reusable on their own: a dataset-agnostic persona substrate, a
vendor-agnostic adversarial gate panel, the mechanical integrity utilities, the two
workflow templates, and the methods documentation. It **documents the method** and
**provides the standalone components + templates** — it is **not** a turnkey clone of the
whole simulation platform. See [What's included vs. what needs the platform](#whats-included-vs-what-needs-the-platform).

## The problem

LLM agents can generate and "run" behavioural hypotheses faster than any human team. The
danger is not idea generation — it is that a **fluent agent will manufacture a
plausible-but-wrong finding and present it with unearned confidence**. For a programme
feeding real human pilots, an unreliable engine is worse than none. This engine treats
**rigour and honesty as first-class, enforced properties**: it pairs a generative
researcher with an adversarial auditor and a small set of mechanical integrity
invariants that a human owns and the machine cannot soften.

## Architecture — four roles

| Role | Reference instantiation | Owns |
|---|---|---|
| **Researcher** | an LLM agent — **Claude Opus 4.8**, run as *fresh short-context stage agents* | topic, hypothesis, design, code, analysis, deliverable |
| **Subjects** | a **local**, non-reasoning model — **Qwen3.6 35B-A3B** — over persona-conditioned prompts | the simulated population's responses; never leaves the local machine |
| **Auditor** | an independent, **different-vendor** adversarial panel — **GPT-5.6-class** | the gates: hypothesis, design, produce |
| **Coordinator** | a human-supervised agent — **Claude Opus 4.8** | fixing the platform, *independently verifying* gates, releasing the batch, integrity sign-off |

Two properties make the split load-bearing: **(a)** the auditor is a *different model
family* from the researcher, so a gate failure is never the researcher grading its own
work; and **(b)** subjects run *locally*, so no subject cognition or persona data is sent
to any cloud service.

> **Model- and dataset-agnostic.** The models named above are the *reference
> instantiation*, not requirements. The gate panel targets any OpenAI-compatible `/v1`
> endpoint; the persona substrate admits any tabular corpus (or a fusion of several). Swap
> in different models or datasets without touching the gates, the invariants, or the
> workflows.

## The pipeline (Stage 0–6)

0. **Topic** — novelty probe × implementability × value-of-information; pick one direction,
   reject the strongest alternatives explicitly.
1–2. **Hypothesis & design** — a minimal-pair contrast around a *deployable, verifiable*
   lever; pre-register estimand, endpoint, effect-modifiers, and analysis.
3. **Design gate** + harness spot-check.
4. **Confirmatory batch** — K blocks × M members, local subjects, pre-registration frozen
   (git tag). *(This step needs the simulation platform — see below.)*
5. **Analysis** — arm-blind, on the realized net estimand.
6. **Deliverable** — an IMRaD report (real citations only) handing a scoped question to a
   human pilot.

Each transition is guarded. Nothing advances on the researcher's say-so. See
[docs/METHODS.md](docs/METHODS.md) for the full whitepaper.

## Quickstart

The engine drives **one study** through two chained workflow templates, with the
multi-hour confirmatory batch released between them by the coordinator.

1. **Author a mandate** — topic + priority, population (a persona-source filter), the
   deployable/verifiable lever, the endpoint (and how it is separated from nominal), the
   construct-validity approach, and the named predecessors to beat. (See
   [workflows/README.md](workflows/README.md) → *Authoring a mandate*.)
2. **Run the `research-design-phase` workflow** — topic → hypothesis gate → design gate →
   integrity → a **frozen, gate-passed pre-registration**.
3. **Coordinator checkpoint** — reviews the return, **independently reproduces the ∅
   disjointness** on the final personas (`python -m engine.disjoint …`), freezes and
   **releases the confirmatory batch** as a background subprocess.
4. **Run the `research-analysis-phase` workflow** — analysis → **strict produce gate** →
   IMRaD **deliverable**.

Steps 2 and 4 are Claude Code Workflow scripts; step 3 (and the batch) run on the
underlying simulation platform. The standalone Python here (`engine/`) is what those steps
call for personas, disjointness, drift-guard, reasoning-off, and the gate panel.

## What's included vs. what needs the platform

**Standalone in this repo (usable on their own):**

- `engine/personas.py` — dataset-agnostic `PersonaSource` (+ `TabularPersonaSource`,
  `FusedPersonaSource`, and the `NemotronSGSource` worked example).
- `engine/disjoint.py` — confirmatory ∅ verification + CLI.
- `engine/driftguard.py` — the batch == pre-registration byte-identical guard.
- `engine/reasoning_off.py` — the reasoning-off (Patch #7) config for local subjects.
- `engine/answer_parser.py` — robust subject-answer parsing (recover the ~10% of coding
  failures that are parser-strictness), bail detection + a constrained re-query, and the
  exclude-not-guess integrity rule. See [docs/HARNESS.md](docs/HARNESS.md).
- `engine/gate_panel.py` — the vendor-agnostic adversarial gate panel, deterministic vote
  rule, and the bounded ≤3-round gate loop.
- `workflows/` — the two workflow templates + how to run them.
- `docs/` — [METHODS.md](docs/METHODS.md) (whitepaper), [GATES.md](docs/GATES.md) (gate
  discipline), [INTEGRITY.md](docs/INTEGRITY.md) (the invariants).

**Depends on the underlying AgentSociety² simulation platform (referenced here, NOT
reimplemented):**

- The **confirmatory-run harness** — Ray-based orchestration, `PersonAgent`, and the
  `group_engine` that actually runs K×M persona-conditioned groups against the local
  subject model, applies stimuli, and collects endpoints. This repo references it and
  documents the contract; it does not ship it.
- The **workflow runtime** — the `.js` templates run inside the Claude Code Workflow tool
  and expect platform files in the study workspace (`run_panel.py`, `group_engine.py`,
  payload builders, a served local subject model, a persona corpus, a `.env` with the
  auditor key). See [workflows/README.md](workflows/README.md) → *Workspace prerequisites*.

## Install

```bash
pip install -e .
# optional extras:
pip install -e ".[gate]"   # openai client, to actually call an auditor endpoint
pip install -e ".[data]"   # pandas, for the persona-corpus file loader
pip install -e ".[all]"    # both
```

The core (personas, disjointness, drift-guard, reasoning-off, the vote rule + gate loop)
has **no required third-party dependencies**. `openai` is only needed to call a live
auditor endpoint; `pandas` only for the corpus file loader.

**Secrets:** the gate panel reads the auditor API key from an **environment variable**
(default `OPENAI_API_KEY`) — never hardcode a key, and never commit a `.env` (it is
gitignored).

## Documentation

- [docs/METHODS.md](docs/METHODS.md) — the methods whitepaper (motivation, architecture,
  pipeline, gate mechanics, invariants, worked examples, limitations).
- [docs/GATES.md](docs/GATES.md) — gate discipline: the 7–9 panel, the vote rule, the
  ≤3-round cap, advance-at-cap vs. rollback, the recurrence detector, the strict produce
  gate.
- [docs/INTEGRITY.md](docs/INTEGRITY.md) — the mechanical invariants and why each exists.
- [docs/HARNESS.md](docs/HARNESS.md) — subject-answer robustness: parser-strictness recovery,
  bail detection + constrained re-query, and the exclude-not-guess rule (grounded in the
  `study_ncd_convert` lesson).
- [examples/nemotron_sg/README.md](examples/nemotron_sg/README.md) — a worked persona
  wiring.

## Scope note (honest framing)

Every output of this engine is an **in-silico simulation feeding a human pilot — not a
trial**. Simulated proportions are **not** real-world rates (**sim% ≠ real rates**); only
**pre-registered between-arm contrasts** are interpretable. The deliverable's job is to
hand a *scoped, pre-registered* question to a human pilot, with the integrity trail
attached. Any numbers in examples or docs are **illustrative** — this repo contains no
benchmarks or performance claims.

## License

MIT — Copyright (c) 2026 Zifeng Xiong. See [LICENSE](LICENSE).
