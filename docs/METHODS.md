# An adversarially-gated LLM-agent hypothesis engine for population-health research

*Methods whitepaper — AgentSociety² research engine. Status: living document.*
*Scope note: every quantitative result below is an **in-silico simulation** output used to
demonstrate the engine's behaviour and to prioritise human pilots. Simulated proportions are
**not** real-world rates; only pre-registered between-arm contrasts are interpretable, and every
claim is scoped to "model-stated" behaviour feeding a downstream human pilot.*

---

## 1. Motivation

Large-language-model agents can generate and "run" behavioural hypotheses at a speed no human
research team can match. The danger is not idea generation — it is that a fluent agent will
manufacture a plausible-but-wrong finding and present it with unearned confidence. For a
population-health programme feeding real pilots (here: an NMRC PHRG-OC grant on Singapore NCD
screening and mental-health help-seeking), an unreliable engine is worse than none.

This engine treats *rigour and honesty as first-class, enforced properties*, not aspirations. It
pairs a generative researcher with an **adversarial auditor** and a set of **mechanical integrity
invariants**, and it is disciplined by a small number of hard rules that a human owns and the
machine cannot soften. The design goal: an in-silico "hypothesis engine" whose outputs are
trustworthy enough to decide which real-world pilots are worth running.

## 2. Architecture — four roles

| Role | Instantiation | Owns |
|---|---|---|
| **Researcher** | LLM agent (Claude), run as *fresh short-context stage agents* | topic, hypothesis, design, code, analysis, deliverable |
| **Subjects** | a **local** model (qwen3.6:35b-a3b, non-reasoning) over persona-conditioned prompts | the simulated population's responses — never leaves the local machine |
| **Auditor** | an independent adversarial panel (a second vendor's model, gpt-5.6) | the gates: hypothesis, design, produce |
| **Coordinator** | a human-owned agent (Claude Opus) | fixing the platform, *independently verifying* gates, releasing the batch, the integrity sign-off |

Two properties make the split load-bearing: (a) **the auditor is a different model family from the
researcher**, so gate failures are not the researcher grading its own work; and (b) **subjects run
locally**, so no subject cognition or persona data is sent to any cloud service. The coordinator is
deliberately *not* a rubber stamp — its job is to catch the researcher understating a gate result
(a failure mode we observed repeatedly; see §7).

## 3. The pipeline (Stage 0–6)

0. **Topic** — novelty probe (Europe PMC) × implementability × value-of-information; pick one
   direction, reject the strongest alternatives explicitly.
1–2. **Hypothesis & design** — a minimal-pair contrast around a *deployable, verifiable* lever;
   pre-register estimand, endpoint, effect-modifiers, and analysis.
3. **Design gate** + harness spot-check.
4. **Confirmatory batch** — K blocks × M members, local subjects, pre-registration frozen (git tag).
5. **Analysis** — arm-blind, on the realized net estimand.
6. **Deliverable** — an IMRaD report (real citations only) that hands a scoped question to a human pilot.

Each transition is guarded. Nothing advances on the researcher's say-so.

## 4. Gate mechanics

- **Panel + vote rule.** A 7–9-member gpt-5.6 panel scores fixed rubric dimensions. Aggregate rule:
  `FAIL ≥ 2 → FAIL`; `PASS ≥ 5 → PASS`; otherwise `REVISE`.
- **≤3-round cap, and material revisions do NOT reset it.** At round 3 the gate must *resolve*, not
  iterate a fourth time: a residual/minor REVISE → **advance-at-cap** with the limitation documented;
  a **fundamental** objection → **roll back / reframe**. The distinction is the whole game.
- **Auto-recurrence-detector.** When the *same* substantive objection recurs across rounds, or goes
  near-unanimous, it is fundamental by definition → hard-stop, never advance-at-cap over it. (In the
  workflow templates this is a dedicated recurrence-judge agent that escalates.)
- **STRICT produce gate.** The final gate has *no* advance-at-cap: a genuine PASS, or an honest
  `INDETERMINATE → pilot`. The engine is allowed to conclude "we could not establish this in silico."

## 5. Integrity invariants (mechanical, coordinator-reproduced)

These are not style preferences; each is asserted in code and independently reproduced by the
coordinator before a batch or a delivery.

1. **Disjointness ∅** — confirmatory personas are provably disjoint from every development/
   calibration draw (distinct seed + explicit dev-exclusion). The coordinator *reproduces* the empty
   intersection; it never trusts the claim. (A distinct seed alone was found insufficient — chance
   collisions occur; explicit exclusion is required.)
2. **Arm-blind endpoint cut** — the conversion/outcome definition is fixed without inspecting
   arm-specific rates.
3. **Drift-guard (`batch == pre-registration`)** — an `assert_matches_payload` check fails the run if
   the executed stimulus diverges from the frozen pre-reg by even one byte.
4. **Binary symmetric recognition-through-harness** — a manipulation check administered *after* all
   endpoint-determining steps, symmetric across arms, run through the real harness — not assumed.
5. **Reasoning-off subjects** — subjects answer as a population would (fast, non-deliberative);
   verified as 0 chain-of-thought tokens through the harness.
6. **Real citations only; sim ≠ real.** No fabricated DOIs, references, or numbers, ever. Simulated
   percentages are never reported as real rates.

## 6. Persona substrate — dataset-agnostic

Subjects are conditioned on **real-data personas**, never a hand-authored pool. The sampling layer
is deliberately **dataset-agnostic**: a `PersonaSource` interface samples a filtered subpopulation
from *any* tabular persona dataset, and a `FusedPersonaSource` draws from a **fusion of several**
datasets (e.g. a national synthetic-persona table for demographics + a survey for
attitudes/behaviour). The Nemotron-Personas-Singapore table is the *reference implementation and
worked example*, not a hard dependency — the same interface admits other national or condition-
specific corpora. Disjointness, dev-exclusion, and drift-guard operate on the abstract source, so
the integrity invariants hold regardless of which dataset(s) back it.

## 7. Orchestration & context economy

The researcher role is run as **fresh short-context stage agents**, not one long-lived agent. The
authoritative study state lives in **git + on-disk artifacts** (pre-registration, gate JSONs,
engine code); a compact handoff is the only context each stage agent reads. This eliminated a large
token blow-up (a single long-lived agent re-processed a >1M-token transcript on every tool call) and
made the pipeline resumable and isolatable. Two chained **Workflow templates** encode the pipeline
deterministically — `research-design-phase` (topic → frozen pre-reg) and `research-analysis-phase`
(batch results → deliverable), with the multi-hour batch released between them by the coordinator.
The gate discipline of §4 lives in the control flow; the human still owns the integrity sign-off of §5.

## 8. Worked examples (engine behaviour, not health claims)

These demonstrate that the engine returns *honest, discriminating* verdicts — including
disconfirmations and self-caught artifacts.

- **Mental-health help-seeking (message lever).** A well-powered in-silico **NULL**: a completed-
  help-seeking-testimony message did not beat bare disclosure on 30-day first-step intention
  (TOST-equivalent within a pre-registered band). The engine's value here was *not* over-claiming a
  difference that was not there — and the null motivated the pivot to *agency-operable* levers.
- **NCD screening default (default vs active choice).** The engine separated **nominal** booking
  from **genuine** conversion and reported that most of the headline default effect was **largely
  definitional** (do-nothing → booked by construction), with only a modest, magnitude-indeterminate
  genuine-intention gain — a measurement warning, not a lever claim.
- **Direct-schedule vs self-book among intenders.** The design gate **failed** a byte-identical
  operationalisation that collapsed the contrast to wording, and the engine **rolled back** to a
  construct-faithful shape rather than grinding a passing verdict — the intended behaviour when two
  gates impose contradictory requirements.

The pattern across all three: the engine is willing to say *null*, *definitional*, or *cannot be
established in silico* — which is exactly what makes a positive result worth a pilot.

## 9. Limitations & the human-pilot handoff

Every output is a **simulation feeding a pilot**, not a trial. In-silico proportions do not
transfer to real attendance/uptake; only relative, pre-registered between-arm contrasts inform which
pilot to prioritise. One-shot text sims cannot fully instantiate some real frictions (e.g. an
experienced scheduling burden); where a construct cannot be made valid in-sim, the engine scopes the
claim narrowly or reframes rather than over-reaching. The deliverable's job is to hand a *scoped,
pre-registered* question to a human pilot, with the integrity trail attached.

## 10. Reproducibility

Frozen pre-registration tags, committed gate JSONs, drift-guarded stimuli, seed-pinned disjoint
persona draws, and the deterministic workflow scripts together make each study re-runnable and each
gate verdict re-auditable. The open framework (§6–7) packages the reusable pieces; a study is then a
mandate + a workspace.

---

*References: to be completed with verified sources only (Europe PMC-indexed). No citation appears
here until its DOI/identifier is checked — fabricated references are prohibited by construction.*
