# Gate discipline

The auditor role of the engine is an **adversarial panel** that stands between every
stage transition. Nothing advances on the researcher's say-so. This document specifies
the panel, the vote rule, the round cap, and — the whole game — how the cap *resolves*.

The mechanics here are implemented in [`engine/gate_panel.py`](../engine/gate_panel.py)
(`run_panel`, `vote`, `run_gate`) and encoded in the two workflow templates
(`runGate` / `runProduceGate` in [`../workflows/`](../workflows/)).

## The panel (7–9 members)

- Each gate is judged by an independent panel of **7–9 reviewers** on a fixed rubric of
  scored dimensions. The reference size is 8; the vote rule is calibrated for the 7–9
  band.
- Reviewers are queried **independently and in parallel** — no reviewer sees another's
  verdict. Each returns a structured JSON verdict:
  `{verdict: PASS|REVISE|FAIL, dimensions: {…int}, blocking_issues: [str], revision_instructions: [str]}`.
- The panel should be a **different model family from the researcher** (reference:
  GPT-5.6-class auditor vs. a Claude researcher), so a gate failure is never the
  researcher grading its own work.
- Reviewers are given a **human-owned auditor mandate** plus an **independent domain
  brief** sourced separately from the researcher's own curated literature — so novelty
  and correctness are judged against an outside anchor, not the researcher's framing.

## The vote rule (deterministic; precedence matters)

```
FAIL >= 2  ->  FAIL
PASS >= 5  ->  PASS
otherwise  ->  REVISE
```

Precedence is load-bearing: two dissenting FAIL votes veto even a majority of PASS
votes. Reviewer calls that error out are tallied as `ERROR` and count toward **neither**
PASS nor FAIL — an outage can never manufacture a PASS.

## The ≤3-round cap (a fix does NOT reset it)

A gate runs at most **three rounds**. Round 1 builds the artifact; each later round
applies fixes that address the prior panel's `blocking_issues` **verbatim**, then
re-panels. Crucially, **a material revision does not reset the counter** — you get three
rounds total, not three rounds per revision. Without this, a gate can be ground to a
PASS by endless re-litigation; the cap forces the loop to *resolve*.

At the cap, the outcome depends on the *kind* of remaining objection:

| Remaining objection at cap | Resolution |
|---|---|
| Residual / minor `REVISE` | **advance-at-cap** — proceed WITH the limitation documented |
| **Fundamental** (recurring or near-unanimous) | **roll back / reframe** — never advance-at-cap |

Distinguishing "residual" from "fundamental" is the entire discipline. Advancing over a
fundamental objection is exactly the failure mode the engine exists to prevent.

## Auto-recurrence detector (what makes an objection "fundamental")

From round 2 on, a dedicated recurrence judge inspects the round history and flags an
objection as **fundamental** when either holds:

- the **same substantive objection recurs** across rounds (the fix did not actually
  resolve it, it just moved), or
- an objection goes **near-unanimous** in a round (roughly half or more of the panel on
  one dimension/point).

A fundamental objection **hard-stops** the loop and escalates to the coordinator
(`ESCALATE-FUNDAMENTAL`). It is never eligible for advance-at-cap. In `engine/gate_panel.py`
this is the `recurrence` hook passed to `run_gate`; in the workflows it is a dedicated
recurrence-judge agent.

## The STRICT produce gate (no advance-at-cap)

The final gate — the produce/claim gate, after data exists — is **strict**: it has
**no advance-at-cap at all**. It resolves only two ways:

- a **genuine PASS** (≥5 PASS votes, no blocking issues), or
- an honest **`INDETERMINATE → pilot`**: the engine is explicitly allowed to conclude
  "we could not establish this in silico" and hand a scoped question to a human pilot
  rather than manufacture a claim.

This is the anti-overclaim backstop. A fluent agent's most dangerous move is to dress up
an unsupported conclusion as a finding; the strict produce gate makes that structurally
impossible — there is no path that ships an unresolved claim. `run_gate(..., strict=True)`
returns `INDETERMINATE-AT-CAP` at the cap; `runProduceGate` in the analysis workflow does
the same.

## Coordinator role

The workflow encodes the *discipline*; a human coordinator still owns the **integrity
sign-off** (see [INTEGRITY.md](INTEGRITY.md)). A recurring failure mode is the researcher
*understating* a gate result to keep moving — the coordinator's job is to cross-check the
committed gate JSONs against the panel's verbatim blocking issues and catch it.
