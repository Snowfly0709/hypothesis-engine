"""
Robust subject-answer parsing + bail detection + constrained re-query.

WHY THIS EXISTS
---------------
A closed-choice questionnaire item asks a simulated subject to pick exactly one of
K frozen options. Two real failure modes turn a *stated* answer into a
``converted=None`` (non-coded) member, and a naive exact-match coder cannot tell them
apart. The study ``study_ncd_convert`` measured both on real batch data:

  1. PARSER-STRICTNESS (~10% of coding failures; genuinely recoverable). The subject
     DID state a valid choice, but the exact-match coder rejected it because of:
       * a trailing / filler word — e.g. the frozen choice ends "…within 30 days" but
         the reply says "Probably — I lean towards going and completing it within
         **the** 30 days" (the real ``study_ncd_convert`` DIRECT-arm case);
       * an embedded JSON / sentinel answer buried in a long narrative — e.g.
         ``… "reason":"…","answer":"Probably — …"`` at the tail of an oversized reply
         (rejected upstream as an "empty or oversized choice answer").
     These are RECOVERABLE: the valid choice is present, only the framing differs.

  2. SUBJECT-BAIL (~88% of coding failures; genuine non-answer, NOT recoverable). Under
     a one-turn, non-reasoning ReAct framing the subject model emits a bare control
     token — ``"done"`` / ``"finish"`` / empty / a stray ``action=<word>`` — instead of
     answering. No choice was ever stated. You must NOT guess one. The correct response
     is a constrained RE-QUERY, and if the subject still bails, EXCLUDE the member
     (leave the endpoint ``None``) — never impute an answer.

This module packages the recovery for mode (1) as a strategy CASCADE (``parse_choice``),
a detector for mode (2) (``is_bail``), and the constrained re-ask string
(``compliance_reprompt``). It is dependency-light: pure standard library, no network, no
SDK.

INTEGRITY RULE (load-bearing)
-----------------------------
``parse_choice`` only ever recovers a choice the subject ACTUALLY STATED (in plain text,
in a distinctive prefix, or in an embedded answer tail). It never converts a bail into an
answer. A member with no stated choice after re-query is EXCLUDED, never guessed — an
excluded member is honest missingness; a guessed one is fabricated data.

See ``docs/HARNESS.md`` for the two patterns, the exclude-not-guess rule, and the
``study_ncd_convert`` grounding (recovery did NOT change that study's verdict).
"""
from __future__ import annotations

import re
from typing import Iterable, Mapping

# --- normalization: fold the cosmetic differences that are NOT semantic ---
_DASHES = {"—": "-", "–": "-", "‒": "-", "―": "-", "−": "-"}  # — – ‒ ― −
_QUOTES = {"“": '"', "”": '"', "‘": "'", "’": "'", "″": '"', "′": "'"}
_TRANSLATE = {ord(k): v for k, v in {**_DASHES, **_QUOTES}.items()}

# a bare control / ReAct token the subject emits INSTEAD of answering (mode 2)
_BAIL_TOKENS = {"done", "finish", "finished", "ok", "okay", "stop", "end", "exit", "n/a", "na", "none", "null"}

# an embedded final-answer tail: JSON ("answer":"…") or a sentinel (Answer: … / **Answer:** …)
_EMBEDDED_JSON = re.compile(r'"answer"\s*:\s*"(.+?)"', re.IGNORECASE | re.DOTALL)
_EMBEDDED_SENTINEL = re.compile(r'(?:\*\*\s*answer\s*\*\*|answer)\s*[:\-]\s*(.+?)(?:\n|$)', re.IGNORECASE)
# a stray ReAct action token: action=word / action: word  (a bail, not an answer)
_REACT_ACTION = re.compile(r'^\s*action\s*[=:]\s*(\S+)\s*$', re.IGNORECASE)

# distinctive-prefix window: try leading-word prefixes from this many words down to the
# SHORTEST length at which the prefix is still unique among the choices. The real recovery
# case ("Probably — I lean towards …" vs the choice "Probably — I will keep it …") diverges
# after word 2, so a fixed 5-word prefix would miss it — we need the shortest UNIQUE lead.
_PREFIX_WORDS_MAX = 6
_PREFIX_WORDS_MIN = 2


def _normalize(s: str) -> str:
    """strip → unify dashes/quotes → casefold → collapse whitespace. Cosmetic-only fold."""
    if not s:
        return ""
    s = str(s).translate(_TRANSLATE)
    s = s.strip().casefold()
    return re.sub(r"\s+", " ", s)


def _prefix_key(choice: str, n_words: int) -> str:
    """The first ``n_words`` normalized words of a choice — a leading signature at that length."""
    return " ".join(_normalize(choice).split()[:n_words])


def _apply_aliases(text: str, aliases: Mapping[str, str] | None) -> str:
    """Map a known non-canonical rendering onto a canonical choice BEFORE matching (optional).

    ``aliases`` is ``{alias_text: canonical_choice}``; matching is on the normalized alias.
    """
    if not aliases:
        return text
    norm = _normalize(text)
    for alias, canonical in aliases.items():
        if _normalize(alias) == norm:
            return canonical
    return text


def _exact(text: str, choices: Iterable[str]) -> str | None:
    """Step 1 — normalized whole-response equality against each choice."""
    nt = _normalize(text)
    if not nt:
        return None
    for c in choices:
        if _normalize(c) == nt:
            return c
    return None


def _distinctive_prefix(text: str, choices: list[str]) -> str | None:
    """Step 2 — match on a choice's distinctive leading words when they UNIQUELY appear.

    Catches the trailing/filler-word case: a reply that opens with a choice's leading
    words but drifts afterwards ("Probably — I lean towards … within **the** 30 days")
    still maps to that choice. For each choice we take the SHORTEST leading-word prefix
    (from ~6 words down to 2) that is unique among the choices — no two choices share it —
    and accept the match when that prefix actually appears in the normalized response.
    A shorter window is what recovers the real case, where the reply diverges from the
    choice's wording after only two words ("Probably —"). We never accept a prefix that is
    shared by two choices, so we never guess between them.
    """
    nt = _normalize(text)
    if not nt:
        return None
    for n in range(_PREFIX_WORDS_MAX, _PREFIX_WORDS_MIN - 1, -1):
        keys = [_prefix_key(c, n) for c in choices]
        for c, key in zip(choices, keys):
            if not key or len(key.split()) < n:   # choice shorter than this window
                continue
            if keys.count(key) != 1:   # not distinctive at this length → skip
                continue
            if key in nt:
                return c
    return None


def _embedded_candidates(text: str) -> list[str]:
    """Step 3 — extract candidate answer strings embedded in a longer narrative.

    Pulls ``"answer":"…"`` JSON tails and ``Answer:`` / ``**Answer:**`` sentinels. Each
    candidate is re-run through steps 1–2 by ``parse_choice``. This is what rescues the
    oversized-narrative-with-embedded-JSON case that upstream rejected wholesale.
    """
    out: list[str] = []
    for m in _EMBEDDED_JSON.finditer(text):
        out.append(m.group(1).strip())
    for m in _EMBEDDED_SENTINEL.finditer(text):
        cand = m.group(1).strip().strip('"').strip("*").strip()
        if cand:
            out.append(cand)
    return out


def parse_choice(response, choices, *, aliases: Mapping[str, str] | None = None) -> dict:
    """Map a subject ``response`` onto one of ``choices`` via a strategy CASCADE.

    First hit wins. Returns ``{"matched": <choice-or-None>, "method": <str>}`` where
    ``method`` is one of ``exact`` / ``prefix`` / ``embedded-exact`` / ``embedded-prefix``
    / ``alias`` / ``none``.

    Cascade
    -------
    1. **exact** — normalized (strip, casefold, collapse whitespace, unify dashes/quotes)
       whole-response equality vs each choice. (Aliases, if given, are folded first.)
    2. **embedded-answer** — extract ``"answer":"…"`` / ``Answer:`` / ``**Answer:**`` tails
       from a long narrative and re-run steps 1 + 3 on each (recovers the oversized-with-
       JSON case). An explicit tail is the subject's authoritative answer, so it is
       consulted before scanning free narrative for a leading prefix.
    3. **distinctive-prefix** — a choice's SHORTEST unique leading words (~2–6) appearing in
       the reply (recovers trailing/filler-word drift: "Probably —…within **the** 30 days").
    4. else ``matched=None`` (``method="none"``).

    NEVER guesses: only a choice the subject actually stated (plainly, as a distinctive
    prefix, or in an embedded tail) is returned. A bail (see ``is_bail``) yields ``None``.
    """
    if response is None:
        return {"matched": None, "method": "none"}
    text = str(response)
    choices = list(choices)

    # optional alias fold, then exact
    aliased = _apply_aliases(text, aliases)
    if aliases and aliased != text:
        hit = _exact(aliased, choices)
        if hit is not None:
            return {"matched": hit, "method": "alias"}

    hit = _exact(text, choices)
    if hit is not None:
        return {"matched": hit, "method": "exact"}

    # An explicit embedded answer tail ("answer":"…" / Answer: …) is the subject's
    # AUTHORITATIVE final answer — prefer it over scanning the surrounding free narrative,
    # which could contain a red herring. (Only kicks in when such a tail exists; a reply
    # with a valid choice + trailing filler and no tail falls through to the prefix step.)
    for cand in _embedded_candidates(text):
        hit = _exact(cand, choices)
        if hit is not None:
            return {"matched": hit, "method": "embedded-exact"}
        hit = _distinctive_prefix(cand, choices)
        if hit is not None:
            return {"matched": hit, "method": "embedded-prefix"}

    hit = _distinctive_prefix(text, choices)
    if hit is not None:
        return {"matched": hit, "method": "prefix"}

    return {"matched": None, "method": "none"}


def is_bail(response) -> bool:
    """True when the response is a NON-answer (mode 2): a bail, not a stated choice.

    True for: ``None`` / empty / whitespace; a bare control token
    (``done``/``finish``/``ok``/``stop``/…); a stray ReAct ``action=<word>`` token; or a
    response with no alphabetic content at all. These carry NO answer — the correct
    handling is a constrained re-query (``compliance_reprompt``) and, if still bailing,
    EXCLUSION. NEVER treat a bail as an answer.

    Note: this flags *bail-shaped* responses; a genuine narrative that happens to contain
    an answer is NOT a bail (it has alphabetic content beyond a single control token), and
    ``parse_choice`` will recover the stated choice from it.
    """
    if response is None:
        return True
    text = str(response).strip()
    if not text:
        return True
    if _REACT_ACTION.match(text):   # action=go / action: done — a control token, no answer
        return True
    norm = _normalize(text)
    if norm in _BAIL_TOKENS:
        return True
    if not re.search(r"[a-z]", norm):   # no alphabetic answer content (digits/punct only)
        return True
    # a single stray word that is not obviously an answer word reads as a bail token
    words = norm.split()
    if len(words) == 1 and words[0] in _BAIL_TOKENS:
        return True
    return False


def compliance_reprompt(question: str, choices: Iterable[str]) -> str:
    """A constrained re-ask: force a verbatim single-choice reply on the re-query attempt.

    Used when a subject bailed (``is_bail``) on the first ask. It re-states the item and
    demands EXACTLY ONE option copied verbatim with nothing else — the most reliable way
    to convert a control-token bail into a codeable answer without leading the subject.
    """
    opts = list(choices)
    numbered = "\n".join(f"  - {c}" for c in opts)
    return (
        f"{str(question).strip()}\n\n"
        "Reply with EXACTLY ONE of these options, copied verbatim, and NOTHING else "
        "(no explanation, no extra words, no 'done'):\n"
        f"{numbered}"
    )


if __name__ == "__main__":  # self-test — asserts the REAL study_ncd_convert patterns
    # frozen affirmation menu (byte-identical across arms in the real study)
    AFFIRM = [
        "Yes — I will definitely keep the appointment and complete it within 30 days",
        "Probably — I will keep it and try to complete it within 30 days",
        "I might — I am unsure whether I will complete it within 30 days",
        "No — I will probably not complete it within 30 days",
    ]

    # (1) exact — a clean verbatim choice matches via exact
    r = parse_choice(AFFIRM[0], AFFIRM)
    assert r == {"matched": AFFIRM[0], "method": "exact"}, r
    print("exact         ->", r["method"], "|", r["matched"][:38], "…")

    # (2) prefix — a valid choice carried with a trailing filler word ("…within THE 30 days")
    trailing = "Probably — I lean towards going and completing it within the 30 days"
    r = parse_choice(trailing, AFFIRM)
    assert r["matched"] == AFFIRM[1] and r["method"] == "prefix", r
    print("prefix        ->", r["method"], "|", r["matched"][:38], "…")

    # (3) embedded — an "answer":"…" tail buried in an oversized narrative
    narrative = (
        "I have been thinking about this a lot and honestly the scheduling is a burden, "
        "but on balance I think I will go ahead. "
        '{"reason":"I lean positive after weighing the burden",'
        '"answer":"Probably — I will keep it and try to complete it within 30 days"}'
    )
    r = parse_choice(narrative, AFFIRM)
    assert r["matched"] == AFFIRM[1] and r["method"].startswith("embedded"), r
    print("embedded      ->", r["method"], "|", r["matched"][:38], "…")

    # (3b) embedded via **Answer:** sentinel
    sentinel = "Weighing it up... **Answer:** No — I will probably not complete it within 30 days"
    r = parse_choice(sentinel, AFFIRM)
    assert r["matched"] == AFFIRM[3] and r["method"].startswith("embedded"), r
    print("embedded-sent ->", r["method"], "|", r["matched"][:38], "…")

    # (2b) bail — a bare "done" is NOT an answer: matched=None AND is_bail True
    r = parse_choice("done", AFFIRM)
    assert r == {"matched": None, "method": "none"}, r
    assert is_bail("done") is True
    print("bail 'done'   -> matched", r["matched"], "| is_bail", is_bail("done"))

    # more bail shapes
    assert is_bail("") is True
    assert is_bail(None) is True
    assert is_bail("   ") is True
    assert is_bail("action=go") is True
    assert is_bail("action: done") is True
    assert is_bail("42") is True                      # no alphabetic answer content
    # a real stated answer is NOT a bail (even with extra narrative)
    assert is_bail(trailing) is False
    assert is_bail(narrative) is False
    print("is_bail on empty/None/action=/'42' -> all True; stated answers -> False")

    # alias fold (optional) — a known non-canonical rendering maps to canonical
    r = parse_choice("yes", AFFIRM, aliases={"yes": AFFIRM[0]})
    assert r["matched"] == AFFIRM[0] and r["method"] == "alias", r
    print("alias         ->", r["method"], "|", r["matched"][:38], "…")

    # compliance_reprompt — constrained, verbatim, lists every option
    rp = compliance_reprompt("Will you complete the screening?", AFFIRM)
    assert "EXACTLY ONE" in rp and "verbatim" in rp
    assert all(c in rp for c in AFFIRM)
    print("compliance_reprompt: constrained verbatim re-ask lists all", len(AFFIRM), "options")

    print("\nanswer_parser self-test OK — recovers parser-strictness, flags bails, never guesses")
