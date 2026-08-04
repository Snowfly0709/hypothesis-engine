"""
Vendor-agnostic adversarial gate panel + deterministic vote rule + bounded loop.

WHAT THIS IS
------------
The auditor role of the engine. Given an artifact under review (the *payload*), a
*rubric* (the dimensions the panel scores), and a *config* (model, base_url, api key
from env, panel size 7-9), this queries an OpenAI-compatible chat endpoint
``n_reviewers`` times INDEPENDENTLY. Each reviewer returns a STRUCTURED verdict:

    {
      "verdict": "PASS" | "REVISE" | "FAIL",
      "dimensions": {<dimension name>: <int score>, ...},
      "blocking_issues": [<str>, ...],
      "revision_instructions": [<str>, ...]
    }

The panel is then aggregated by a DETERMINISTIC vote rule (precedence matters):

    FAIL >= 2  -> FAIL
    PASS >= 5  -> PASS
    otherwise  -> REVISE

WHY IT MATTERS
--------------
The auditor should be a DIFFERENT model family from the researcher, so a gate failure
is not the researcher grading its own homework. This module is vendor-agnostic on
purpose: point it at any OpenAI-compatible ``/v1`` endpoint (reference auditor:
GPT-5.6-class). The API key is ALWAYS read from an environment variable — never
hardcode a secret. The ``openai`` client is imported lazily; if it is absent the
module degrades gracefully (build your own ``run_panel`` and still use the vote rule
and the loop helper).

THE LOOP (see docs/GATES.md)
----------------------------
``run_gate`` implements the <=3-round cap. A build/fix is applied, the panel votes; a
FIX DOES NOT RESET THE COUNT. At the cap without a PASS, a residual/minor REVISE may
advance-at-cap WITH the limitation documented, BUT a fundamental objection (a
recurring or near-unanimous one — surfaced by the ``recurrence`` hook) must roll back
/ reframe and NEVER advance-at-cap. The final "produce" gate runs this with no
advance-at-cap at all (genuine PASS or honest INDETERMINATE -> pilot).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence


# --------------------------------------------------------------------------- #
# Config                                                                       #
# --------------------------------------------------------------------------- #
@dataclass
class PanelConfig:
    """How to reach the auditor endpoint and how big the panel is.

    The API key is read from the environment (``api_key_env``), NEVER passed inline
    and NEVER hardcoded. ``base_url`` lets you point at any OpenAI-compatible ``/v1``
    (a second vendor's cloud, a gateway, a local server).
    """
    model: str                                   # e.g. a GPT-5.6-class auditor model id
    base_url: str = "https://api.openai.com/v1"
    api_key_env: str = "OPENAI_API_KEY"          # env var NAME, not the key itself
    n_reviewers: int = 8                          # panel size; keep within 7-9
    temperature: float = 1.0
    max_completion_tokens: int = 4000
    request_timeout: int = 300
    max_retries: int = 3

    def api_key(self) -> str:
        key = os.environ.get(self.api_key_env)
        if not key:
            raise RuntimeError(
                f"gate panel: API key env var {self.api_key_env!r} is not set. "
                f"Export it (never hardcode a secret; keep it out of git)."
            )
        return key

    def __post_init__(self) -> None:
        if not (7 <= self.n_reviewers <= 9):
            # not fatal, but the vote rule (PASS>=5, FAIL>=2) is calibrated for a 7-9 panel
            raise ValueError(
                f"n_reviewers={self.n_reviewers} is outside the 7-9 band the vote rule "
                f"(PASS>=5, FAIL>=2) is calibrated for."
            )


@dataclass
class Rubric:
    """The dimensions the panel scores + a per-gate output contract prepended to the
    reviewer's instructions. ``system_preamble`` is where you put the human-owned
    auditor mandate / independent domain brief."""
    gate: str
    dimensions: Sequence[str]
    instructions: str                              # what to judge, in prose
    system_preamble: str = ""                      # auditor mandate + independent brief
    score_min: int = 1
    score_max: int = 5

    def contract(self) -> str:
        dims = ", ".join(f"{d}:{self.score_min}-{self.score_max}" for d in self.dimensions)
        return (
            f"{self.instructions}\n\n"
            f"Return ONLY a JSON object of exactly this shape:\n"
            f'{{"gate": "{self.gate}", "verdict": "PASS"|"REVISE"|"FAIL", '
            f'"dimensions": {{{dims}}}, "blocking_issues": [<str>], '
            f'"revision_instructions": [<str>]}}'
        )


# --------------------------------------------------------------------------- #
# The deterministic vote rule                                                  #
# --------------------------------------------------------------------------- #
def vote(verdicts: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Aggregate reviewer verdicts by the binding rule.

    Precedence (order matters): ``FAIL>=2 -> FAIL``; else ``PASS>=5 -> PASS``; else
    ``REVISE``. Returns ``{"tally", "aggregate", "verdicts"}``. Reviewers whose call
    errored are tallied as ``ERROR`` and count toward neither PASS nor FAIL (so an
    outage cannot manufacture a PASS).
    """
    n_pass = sum(1 for v in verdicts if v.get("verdict") == "PASS")
    n_revise = sum(1 for v in verdicts if v.get("verdict") == "REVISE")
    n_fail = sum(1 for v in verdicts if v.get("verdict") == "FAIL")
    n_err = sum(1 for v in verdicts if v.get("verdict") not in ("PASS", "REVISE", "FAIL"))

    if n_fail >= 2:
        agg = "FAIL"
    elif n_pass >= 5:
        agg = "PASS"
    else:
        agg = "REVISE"

    return {
        "tally": {"PASS": n_pass, "REVISE": n_revise, "FAIL": n_fail, "ERROR": n_err},
        "aggregate": agg,
        "verdicts": list(verdicts),
    }


# --------------------------------------------------------------------------- #
# Running the panel against an OpenAI-compatible endpoint                      #
# --------------------------------------------------------------------------- #
def _one_review(client: Any, cfg: PanelConfig, system: str, user: str, i: int) -> dict[str, Any]:
    for attempt in range(cfg.max_retries):
        try:
            resp = client.chat.completions.create(
                model=cfg.model,
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": user}],
                max_completion_tokens=cfg.max_completion_tokens,
                temperature=cfg.temperature,
                response_format={"type": "json_object"},
                timeout=cfg.request_timeout,
            )
            v = json.loads(resp.choices[0].message.content)
            v["_reviewer"] = i
            return v
        except Exception as e:  # noqa: BLE001 - last attempt is surfaced as an ERROR verdict
            if attempt == cfg.max_retries - 1:
                return {"_reviewer": i, "verdict": "ERROR", "error": str(e)}
    return {"_reviewer": i, "verdict": "ERROR", "error": "unreachable"}


def run_panel(payload: str, rubric: Rubric, cfg: PanelConfig) -> dict[str, Any]:
    """Query the auditor panel ``cfg.n_reviewers`` times and aggregate by the vote rule.

    ``payload`` is the artifact under review as text (JSON or prose). Requires the
    ``openai`` python client (imported lazily); if it is absent, raises ImportError
    with guidance to supply your own reviewer callable and still use ``vote(...)`` /
    ``run_gate(...)``. Returns ``{"tally", "aggregate", "verdicts"}`` from ``vote``.
    """
    try:
        from openai import OpenAI  # lazy: only needed to actually call an endpoint
    except ImportError as e:  # pragma: no cover
        raise ImportError(
            "gate_panel.run_panel needs the `openai` client (pip install openai). "
            "Or run reviewers yourself and pass their verdicts to gate_panel.vote(...)."
        ) from e

    client = OpenAI(base_url=cfg.base_url, api_key=cfg.api_key())
    system = (rubric.system_preamble + "\n\n" if rubric.system_preamble else "") + rubric.contract()

    import concurrent.futures
    with concurrent.futures.ThreadPoolExecutor(max_workers=cfg.n_reviewers) as ex:
        futs = [ex.submit(_one_review, client, cfg, system, payload, i)
                for i in range(1, cfg.n_reviewers + 1)]
        verdicts = [f.result() for f in futs]

    return vote(verdicts)


# --------------------------------------------------------------------------- #
# The bounded gate loop (<=3 rounds; a fix does NOT reset the count)           #
# --------------------------------------------------------------------------- #
@dataclass
class GateResult:
    gate: str
    verdict: str                                   # PASS | FAIL | REVISE-AT-CAP | ESCALATE-FUNDAMENTAL | INDETERMINATE-AT-CAP
    round: int
    history: list[dict[str, Any]] = field(default_factory=list)
    reason: str = ""


def run_gate(
    build_or_fix: Callable[[int, dict[str, Any] | None], None],
    run_panel_fn: Callable[[int], dict[str, Any]],
    *,
    gate: str = "gate",
    max_rounds: int = 3,
    recurrence: Callable[[list[dict[str, Any]]], dict[str, Any]] | None = None,
    strict: bool = False,
) -> GateResult:
    """Drive one gate through the <=``max_rounds`` cap. A FIX DOES NOT RESET THE COUNT.

    Parameters
    ----------
    build_or_fix(round, prior_panel_result)
        Round 1 builds the artifact; rounds 2+ apply fixes addressing the prior
        panel's blocking issues (verbatim). It mutates the workspace; returns nothing.
    run_panel_fn(round) -> dict
        Runs the panel for this round and returns a ``vote``-shaped dict
        (``{"tally", "aggregate", "verdicts"}``). Wire this to :func:`run_panel`.
    recurrence(history) -> {"fundamental": bool, "summary": str}
        Optional hook (see docs/GATES.md). From round 2 on, decides whether the SAME
        substantive objection recurs across rounds OR goes near-unanimous — that is
        FUNDAMENTAL by definition and HARD-STOPS the loop (roll back / reframe),
        NEVER advance-at-cap over it.
    strict
        If True (the produce gate), there is NO advance-at-cap: reaching the cap
        without a genuine PASS returns ``INDETERMINATE-AT-CAP`` (honest -> pilot),
        never a manufactured pass.

    Returns
    -------
    GateResult with a terminal verdict:
      * ``PASS``                    — >=5 PASS votes this round
      * ``FAIL``                    — >=2 FAIL votes this round (escalate)
      * ``ESCALATE-FUNDAMENTAL``    — recurrence hook flagged a fundamental objection
      * ``REVISE-AT-CAP``           — cap reached, residual/minor REVISE only (non-strict)
      * ``INDETERMINATE-AT-CAP``    — cap reached, strict gate (honest -> pilot)
    """
    history: list[dict[str, Any]] = []
    for rnd in range(1, max_rounds + 1):
        prior = history[-1] if history else None
        build_or_fix(rnd, prior)
        res = run_panel_fn(rnd)
        history.append(res)

        tally = res.get("tally", {})
        if tally.get("PASS", 0) >= 5:
            return GateResult(gate, "PASS", rnd, history)

        # recurrence detector from round 2: a recurring / near-unanimous objection is
        # FUNDAMENTAL -> hard-stop; never advance-at-cap over it.
        if recurrence is not None and rnd >= 2:
            r = recurrence(history) or {}
            if r.get("fundamental"):
                verdict = "INDETERMINATE-FUNDAMENTAL" if strict else "ESCALATE-FUNDAMENTAL"
                return GateResult(gate, verdict, rnd, history, reason=r.get("summary", ""))

        if tally.get("FAIL", 0) >= 2:
            return GateResult(gate, "FAIL", rnd, history)
        # else REVISE and round < max_rounds -> loop applies fixes (count NOT reset)

    # cap reached without a PASS, not flagged fundamental
    if strict:
        return GateResult(gate, "INDETERMINATE-AT-CAP", max_rounds, history)
    return GateResult(gate, "REVISE-AT-CAP", max_rounds, history)
