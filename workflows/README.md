# AgentSociety² research-engine workflows

Two chained **Workflow** templates that drive ONE population-health study through the
adversarially-gated pipeline using **fresh short-context agents** (no 1M-token transcript
re-processing — that was the Anthropic-usage blow-up we fixed). Each run is **isolated per
study**: it reads only its `args` + its own workspace, never another study or a prior
workflow's transcript.

## The two-phase split (why two files)

```
[ research-design-phase ]  topic → hypothesis gate → design gate → integrity → FROZEN pre-reg
          │
          │   ← coordinator reviews the return, INDEPENDENTLY reproduces ∅ disjointness,
          │     then releases the ~32h confirmatory batch as a background subprocess
          ▼
[ batch ]  local qwen3.6 subjects, K×M groups   (NOT a workflow — a multi-hour subprocess)
          │
          ▼
[ research-analysis-phase ]  analysis → STRICT produce gate → IMRaD deliverable
```

A workflow orchestrates *agents*, not a multi-hour subprocess; and the batch must not start
until a human/coordinator has independently reproduced the ∅ disjointness proof. Hence the split.

## Files
- `research_design_phase.js` — phase 1 (topic → gate-passed, frozen pre-registration)
- `research_analysis_phase.js` — phase 2 (batch results → deliverable)

## How to invoke

These are Claude Code **Workflow** scripts (run via the `Workflow` tool). Workflows require
explicit opt-in — ask Claude to *"run the research-design-phase workflow"* (or include the
`ultracode` keyword). Save the file into `.claude/workflows/` to invoke it **by name**, or run
it **by scriptPath**.

**`research-design-phase`** — `args`:
```json
{ "workspace": "/path/to/studies/study_NEW",
  "mandate":   "<full mandate text — see 'Authoring a mandate' below>" }
```
**`research-analysis-phase`** — `args`:
```json
{ "workspace": "/path/to/studies/study_NEW",
  "batch_dir": "/path/to/studies/study_NEW/hypothesis/groups" }
```

Example:
```
Workflow({ name: "research-design-phase", args: {
  workspace: "/path/to/studies/screening_reminders",
  mandate:   "Topic: NCD screening uptake ... Population: <persona-source filter> ... Lever: <deployable, agency-controllable> ... Endpoint: <conversion, separated from nominal> ... Predecessors to beat: <your prior studies> ..."
}})
```

## What the templates guarantee (the 3 locked design decisions)

| Decision | Where it lives |
|---|---|
| **Fully autonomous gates** | `runGate()` — deterministic vote rule (`FAIL≥2→FAIL / PASS≥5→PASS / else REVISE`) + hard `≤3`-round cap; no per-round human approval |
| **Auto-recurrence-detector** | from round 2, a `recurrence`-judge agent flags when the SAME objection recurs across rounds or goes near-unanimous → `ESCALATE-FUNDAMENTAL` **hard-stop** (never advance-at-cap over a fundamental) |
| **Two-phase split** | two independent workflows; the batch runs between them, coordinator-released |
| **STRICT produce gate** | `runProduceGate()` — no advance-at-cap; genuine PASS or honest `INDETERMINATE→pilot` |
| **Per-study isolation** | reads ONLY `args` + `workspace`; new topic = a brand-new run |

## Workspace prerequisites (must exist in `workspace` before running)

- `run_env_qwen36.sh` (Patch #7 non-reasoning env), `../.venv` (python), `.env` (OpenAI key for
  the gpt-5.6 gate — gitignored, **NEVER** committed)
- `run_panel.py` (the gpt-5.6 gate), `group_engine.py` (harness), `build_hypothesis_payload.py` /
  `build_design_payload.py`, `analyze_confirmatory.py`, `verify_disjoint.py`, nemotron persona sampling
- qwen3.6:35b-a3b served locally (subjects) + the Nemotron-Personas-Singapore dataset

**Easiest setup:** copy a completed study workspace as the toolchain template; the
`mandate` then drives the study-specific content.

## Authoring a mandate (the only topic input)

Include: topic + MOH priority; population (Nemotron-SG filter); the **deployable, verifiable
lever** an agency/government can actually control; the endpoint (+ how it is separated from
nominal booking); the construct-validity approach; and the named predecessors to beat on
novelty. See [docs/METHODS.md](../docs/METHODS.md) for the pipeline and worked examples.

## Coordinator checkpoints (deliberately NOT automated)

Between the phases the coordinator: reviews the design-phase return, **independently reproduces
∅ disjointness** on the final personas, freezes + releases the batch, and verifies produce-gate
honesty + **citation reality** (real DOIs) before anything reaches the principal. The workflow
encodes the *discipline*; the human still owns the integrity sign-off.
