"""
Drift-guard — batch == pre-registration, to the byte.

THE INVARIANT
-------------
What the confirmatory batch actually runs must be BYTE-IDENTICAL to the frozen
pre-registration. Not "equivalent", not "close" — identical. One character of
divergence between the executed stimulus/config and the frozen pre-reg must fail the
whole run, loudly, before any data is collected.

WHY
---
An adversarially-gated engine is only as trustworthy as the guarantee that the thing
that passed the design gate is the thing that ran. Any silent edit — a reworded
prompt, a flipped default, a changed effect-modifier list — between "gate PASS +
freeze" and "batch executes" reopens the door to a plausible-but-wrong finding that
looks pre-registered but is not. The pre-registration is frozen as a git tag; this
check asserts the live payload still matches it, field by field, before the batch is
allowed to start.

USAGE
-----
    from engine.driftguard import assert_matches
    frozen = json.load(open("prereg_frozen.json"))
    live   = build_live_payload()
    assert_matches(frozen, live)          # raises AssertionError on the first diverging field
"""
from __future__ import annotations

from typing import Iterable, Mapping

_MISSING = object()


def assert_matches(
    frozen: Mapping,
    live: Mapping,
    *,
    keys: Iterable[str] | None = None,
) -> None:
    """Assert ``live`` matches the frozen pre-registration, naming the FIRST divergence.

    Parameters
    ----------
    frozen : the frozen pre-registration payload (source of truth).
    live   : what the batch is about to execute.
    keys   : optional explicit subset of top-level keys to check. If ``None``, the
             UNION of both payloads' keys is checked, so a field that appears in one
             but not the other is also a divergence (a silently added/removed field
             is drift too).

    Raises
    ------
    AssertionError
        On the first field whose value diverges (or is present in one payload only).
        The message names the field and shows both values — one character of
        divergence fails the whole run.
    """
    if keys is None:
        check = list(dict.fromkeys([*frozen.keys(), *live.keys()]))  # union, stable order
    else:
        check = list(keys)

    for k in check:
        fv = frozen.get(k, _MISSING)
        lv = live.get(k, _MISSING)
        if fv is _MISSING:
            raise AssertionError(
                f"drift-guard: field {k!r} present in live but ABSENT from frozen "
                f"pre-registration (live={lv!r}) — batch != pre-reg"
            )
        if lv is _MISSING:
            raise AssertionError(
                f"drift-guard: field {k!r} present in frozen pre-registration but "
                f"ABSENT from live (frozen={fv!r}) — batch != pre-reg"
            )
        if fv != lv:
            raise AssertionError(
                f"drift-guard: field {k!r} diverges — "
                f"frozen={fv!r} != live={lv!r}. batch must equal pre-registration "
                f"to the byte; freeze, re-gate, or fix the drift."
            )
    # all checked fields identical -> silent success (the guard only speaks on failure)


if __name__ == "__main__":  # tiny self-check / demo
    frozen = {"stimulus": "Book your screening today.", "endpoint": "genuine_conversion", "n": 1920}
    ok = dict(frozen)
    assert_matches(frozen, ok)
    print("identical payload -> OK")

    drifted = dict(frozen, stimulus="Book your screening today!")  # one char differs
    try:
        assert_matches(frozen, drifted)
    except AssertionError as e:
        print("caught expected drift:", e)
