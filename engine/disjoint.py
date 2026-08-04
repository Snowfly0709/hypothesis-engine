"""
Confirmatory disjointness — the empty-intersection invariant.

THE INVARIANT
-------------
Confirmatory personas MUST be provably disjoint from every development / tuning /
calibration draw. If a persona the engine "tuned on" reappears in the confirmatory
batch, the result is contaminated: the batch is no longer an out-of-sample test.

THE LOAD-BEARING LESSON (why a distinct seed alone is NOT enough)
-----------------------------------------------------------------
It is tempting to think that drawing the confirmatory set with a *different random
seed* than the dev set guarantees no overlap. It does NOT. Two independent random
draws from the same frame collide by chance — in a real draw of a 1920-persona
confirmatory set against a 352-persona dev set we observed roughly ~13 chance
overlaps. A distinct seed changes *which* personas are drawn; it does nothing to
prevent the same id landing in both draws.

The fix is not statistical, it is structural: the dev/tuning ids must be
**EXPLICITLY EXCLUDED** from the confirmatory sampling frame BEFORE the draw.
``personas.sample_disjoint`` does exactly this (it passes ``exclude_ids=dev_ids``
into the deterministic sampler), so the intersection is empty by construction, not
by luck.

COORDINATOR REPRODUCES IT
-------------------------
The engine asserting ``∅`` is necessary but not sufficient. A human coordinator
independently re-derives the empty intersection from ``(source, study, phase,
dev_ids)`` — the same inputs, a fresh process — BEFORE any confirmatory batch runs.
The claim is never trusted; it is reproduced.

CLI
---
    python -m engine.disjoint --confirmatory ids_conf.txt --dev ids_dev.txt
      (one id per line; exits 0 iff the intersection is empty, else 1 and prints
       the overlapping ids)
"""
from __future__ import annotations

from typing import Iterable


def verify_disjoint(confirmatory_ids: Iterable[str], dev_ids: Iterable[str]) -> set[str]:
    """Return the INTERSECTION of the confirmatory and dev id sets.

    The caller asserts the returned set is empty::

        overlap = verify_disjoint(conf_ids, dev_ids)
        assert overlap == set(), f"disjointness violated: {sorted(overlap)}"

    Returning the intersection (rather than a bool) is deliberate: on a violation the
    coordinator needs to SEE which ids leaked, not just that something did.
    """
    conf = {str(i) for i in confirmatory_ids}
    dev = {str(i) for i in dev_ids}
    return conf & dev


def _read_ids(path: str) -> list[str]:
    """One id per line; blanks and ``#`` comments ignored."""
    ids: list[str] = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            ids.append(s)
    return ids


def _main(argv: list[str] | None = None) -> int:
    import argparse

    ap = argparse.ArgumentParser(
        prog="python -m engine.disjoint",
        description="Verify confirmatory personas are disjoint from dev/tuning personas "
                    "(exit 0 iff intersection is empty).",
    )
    ap.add_argument("--confirmatory", required=True, help="file: confirmatory ids, one per line")
    ap.add_argument("--dev", required=True, help="file: dev/tuning ids, one per line")
    ns = ap.parse_args(argv)

    conf = _read_ids(ns.confirmatory)
    dev = _read_ids(ns.dev)
    overlap = verify_disjoint(conf, dev)

    print(f"confirmatory: {len(set(conf))} unique ids")
    print(f"dev/tuning  : {len(set(dev))} unique ids")
    if overlap:
        print(f"DISJOINTNESS VIOLATED: {len(overlap)} overlapping id(s):")
        for i in sorted(overlap):
            print(f"  {i}")
        print("A distinct seed alone is insufficient — EXCLUDE dev ids from the "
              "confirmatory frame (see personas.sample_disjoint) and re-draw.")
        return 1
    print("OK: confirmatory ∩ dev = ∅  (coordinator must reproduce this independently "
          "before releasing the batch)")
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
