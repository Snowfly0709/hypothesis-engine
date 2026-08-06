# Harness robustness — parsing subject answers without fabricating them

When a simulated subject answers a closed-choice item, the harness must turn a free-text
model reply into exactly one of the K frozen options — or record that no answer was given.
Getting this wrong in either direction corrupts the study:

- **Too strict** and you discard valid answers as if the subject never responded, inflating
  missingness and shrinking power.
- **Too loose** (guessing when the subject bailed) and you fabricate data, which is worse —
  a manufactured answer is indistinguishable from a real one downstream.

This engine treats answer-coding as a place where **rigour and honesty are enforced**, not
assumed. The rule is simple: **recover every answer the subject actually stated; exclude —
never guess — every member who stated none.** [`engine/answer_parser.py`](../engine/answer_parser.py)
packages the two patterns below; it is pure standard library (no network, no SDK) and
self-tested (`python -m engine.answer_parser`).

The two patterns are grounded in a real finding from the `study_ncd_convert` batch, where a
naive exact-match coder left **425 members with `converted=None`** and drove the study to a
NOT-IDENTIFIED verdict. Auditing those 425 non-codes separated two distinct causes.

---

## Pattern 1 — parser-strictness recovery (`parse_choice`)

**What.** The subject **did** state a valid choice, but an exact-match coder rejected it for
a cosmetic reason. `parse_choice(response, choices, *, aliases=None)` runs a strategy
**cascade**, first hit wins, and returns `{"matched": <choice|None>, "method": <str>}`:

1. **exact** — normalized (strip, casefold, collapse whitespace, unify dashes `— – −` and
   quotes) whole-response equality vs each choice.
2. **embedded-answer** — extract an `"answer":"…"` JSON tail or an `Answer:` / `**Answer:**`
   sentinel from a long narrative and re-run the match on it. An explicit tail is the
   subject's authoritative answer, so it is consulted before scanning free narrative.
3. **distinctive-prefix** — match a choice's **shortest unique leading words** (~2–6) when
   they appear in the reply. This recovers trailing / filler-word drift.

**Why / the lesson.** In `study_ncd_convert` this was **~10% of the coding failures and
genuinely recoverable**. The real cases:

- **Trailing filler word** — the frozen choice ends `…within 30 days`, but the reply was
  `"Probably — I lean towards going and completing it within the 30 days"`. Exact match
  fails on the inserted `the`; the distinctive-prefix step matches on the unique lead
  `"Probably —"` (the reply diverges from the choice's wording after two words, which is
  why the prefix window shrinks to the shortest *unique* length rather than a fixed one).
- **Embedded JSON in an oversized narrative** — a long reply that upstream rejected as an
  "empty or oversized choice answer" but that carries `… "reason":"…","answer":"Probably —
  …"` at its tail. The embedded-answer step lifts that tail out and codes it.

`parse_choice` **never guesses**: a distinctive prefix is accepted only when it is unique
among the choices (never shared by two), so it can never break a tie by inventing a pick.

## Pattern 2 — bail detection + constrained re-query (`is_bail`, `compliance_reprompt`)

**What.** The subject emitted a **non-answer**: empty text, a bare control token
(`done` / `finish` / `ok` / `stop` / …), a stray ReAct `action=<word>` token, or a reply
with no alphabetic answer content at all. `is_bail(response) -> bool` detects this.
`compliance_reprompt(question, choices) -> str` builds the constrained re-ask —
*"Reply with EXACTLY ONE of these options, copied verbatim, and NOTHING else …"* — used on
the re-query attempts to convert a bail into a codeable answer without leading the subject.

**Why / the lesson.** In `study_ncd_convert` this was **~88% of the coding failures and
genuinely NOT recoverable**. Under a one-turn, non-reasoning ReAct framing the local subject
model frequently answered a choice item with a bare `"done"` (or empty / interrupted text)
on **every** re-query attempt — no valid choice, no embedded answer, no explicit settle
anywhere. Of the 355 members whose affirmation step ran but never coded, **332–336 were
all-`"done"` bails**; a further 70 of the 425 were structurally ineligible (a required
endpoint step never ran for them). These are **true non-responses, not formatting
artifacts**. The correct handling is: re-query with `compliance_reprompt`, and if the
subject still bails, **EXCLUDE the member (endpoint left `None`) — never impute an answer.**

---

## The integrity rule: exclude, never guess

A member with no stated choice after a constrained re-query is **EXCLUDED**, not guessed.
This is load-bearing:

- An **excluded** member is honest missingness — it shows up in the missingness audit, can
  trip a missingness flag, and bounds the estimand (worst-case) rather than biasing it.
- A **guessed** member is fabricated data — indistinguishable downstream from a real
  response, and exactly the "plausible-but-wrong finding presented with unearned
  confidence" this engine exists to prevent.

`parse_choice` structurally cannot cross this line: it only ever returns a choice the
subject actually stated (plainly, in a distinctive prefix, or in an embedded tail), and it
returns `None` on a bail. Recovery makes the *parsing* more forgiving and the *re-query*
more insistent; it never makes the *coding* more generous.

## What this did NOT change (the `study_ncd_convert` grounding)

This robustness work is **forward-looking**. Applied post-hoc to `study_ncd_convert` as an
arm-blind sensitivity check, recovery moved the numbers **negligibly and did not change the
verdict**: complete-case E1 shifted `+0.073 → +0.074`, the pre-registered worst-case bound
stayed negative and CI-excluded-0 (`−0.038 → −0.030`), and the study **remained
NOT-IDENTIFIED**. Only ~23 of 425 non-codes were recoverable; the missingness was dominated
by genuine `"done"`-bail (~332–336) and by an arm-asymmetric step that structurally cannot
be recovered without imputation (~70). The lesson is that **most non-codes were real
non-answers, not a harness artifact** — and that the honest response to a real non-answer is
exclusion, not a guess. `study_ncd_convert`'s released result stands, recovery-verified
unchanged; the module exists so future studies parse the recoverable ~10% up front and
handle the rest as bails from the start.
