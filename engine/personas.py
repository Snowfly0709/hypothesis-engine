"""
Dataset-agnostic persona substrate for the AgentSociety² research engine.

The engine conditions its simulated subjects on REAL-DATA personas (never a hand-authored
pool). This module makes that substrate independent of any single dataset:

  * `PersonaSource`         - abstract interface: sample a filtered subpopulation, by seed,
                              excluding given ids, from ANY backing dataset.
  * `TabularPersonaSource`  - reference source over any tabular file (CSV/Parquet/DataFrame)
                              with a column mapping + a filter predicate.
  * `FusedPersonaSource`    - draw from a FUSION of several datasets: either CONCATENATE
                              disjoint pools, or JOIN attributes on a shared key so one persona
                              carries fields from multiple corpora (e.g. demographics from a
                              synthetic-persona table + attitudes from a survey).
  * `NemotronSGSource`      - the WORKED EXAMPLE (Nemotron-Personas-Singapore). It is one
                              instance of the interface, NOT a dependency of the engine.

The integrity invariants (disjointness, dev-exclusion, seed-pinning) operate on the ABSTRACT
source, so they hold regardless of which dataset(s) back it. See `sample_disjoint`.
"""
from __future__ import annotations

import hashlib
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Callable, Iterable, Mapping, Sequence


@dataclass(frozen=True)
class Persona:
    """One simulated subject. `pid` is stable across runs (used for disjointness);
    `attrs` is the arbitrary real-data attribute bag the prompt template consumes."""
    pid: str
    attrs: Mapping[str, object] = field(default_factory=dict)


def _stable_seed(*parts: object) -> int:
    """Deterministic, run-stable seed from arbitrary parts (avoids wall-clock/PRNG entropy
    so a study's persona draw is exactly reproducible from its pre-registration)."""
    h = hashlib.sha256("::".join(map(str, parts)).encode()).hexdigest()
    return int(h[:16], 16)


class PersonaSource(ABC):
    """Sample a filtered subpopulation from some backing dataset(s)."""

    @abstractmethod
    def all_ids(self) -> Sequence[str]:
        """Every persona id available AFTER the source's standing filter (e.g. screening-
        eligible older adults). Used to prove disjointness and to size draws."""

    @abstractmethod
    def get(self, pid: str) -> Persona:
        """Materialise one persona by id."""

    def sample(
        self,
        n: int,
        *,
        seed_key: object,
        exclude_ids: Iterable[str] = (),
    ) -> list[Persona]:
        """Deterministically draw `n` distinct personas, excluding `exclude_ids`.
        `seed_key` should encode the study + phase (e.g. "study_x/confirmatory") so the
        confirmatory draw is reproducible AND provably distinct from dev/calibration draws."""
        pool = [i for i in self.all_ids() if i not in set(exclude_ids)]
        if n > len(pool):
            raise ValueError(f"requested {n} personas but only {len(pool)} available after exclusion")
        # deterministic Fisher-Yates using a stable, seed_key-derived stream
        rnd = _DeterministicRandom(_stable_seed(seed_key, len(pool)))
        pool = list(pool)
        for i in range(len(pool) - 1, len(pool) - 1 - n, -1):
            j = rnd.below(i + 1)
            pool[i], pool[j] = pool[j], pool[i]
        chosen = pool[-n:]
        return [self.get(pid) for pid in chosen]


class _DeterministicRandom:
    """Tiny splittable deterministic RNG (no global state, reproducible across machines)."""
    def __init__(self, seed: int):
        self._s = seed & ((1 << 64) - 1)

    def _next(self) -> int:
        # splitmix64
        self._s = (self._s + 0x9E3779B97F4A7C15) & ((1 << 64) - 1)
        z = self._s
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & ((1 << 64) - 1)
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & ((1 << 64) - 1)
        return z ^ (z >> 31)

    def below(self, n: int) -> int:
        return self._next() % n


class TabularPersonaSource(PersonaSource):
    """A `PersonaSource` over any tabular dataset (CSV / Parquet / pandas DataFrame).

    `rows` is any iterable of dict-like records (pass a DataFrame's `.to_dict("records")`,
    a csv.DictReader, etc. — the engine does not care where the table came from).
    `id_col`    names the stable id column.
    `keep`      is an optional standing filter (e.g. screening-eligible older adults).
    `attr_map`  optionally renames/selects columns into the persona attribute bag.
    """
    def __init__(
        self,
        rows: Iterable[Mapping[str, object]],
        *,
        id_col: str,
        keep: Callable[[Mapping[str, object]], bool] | None = None,
        attr_map: Mapping[str, str] | None = None,
    ):
        self._by_id: dict[str, Mapping[str, object]] = {}
        for r in rows:
            if keep is not None and not keep(r):
                continue
            self._by_id[str(r[id_col])] = r
        self._attr_map = attr_map

    def all_ids(self) -> Sequence[str]:
        return list(self._by_id.keys())

    def get(self, pid: str) -> Persona:
        r = self._by_id[pid]
        if self._attr_map is None:
            attrs = dict(r)
        else:
            attrs = {out: r.get(src) for out, src in self._attr_map.items()}
        return Persona(pid=pid, attrs=attrs)


class FusedPersonaSource(PersonaSource):
    """Sample from a FUSION of several sources.

    mode="concat": pools are concatenated (ids namespaced by `tag` to stay distinct) — use
                   when the datasets describe different subpopulations.
    mode="join":   attributes are JOINED on a shared key so one persona carries fields from
                   every source — use to enrich a base table (e.g. synthetic demographics)
                   with another (e.g. survey attitudes). The FIRST source defines the id set.
    """
    def __init__(self, sources: Mapping[str, PersonaSource], *, mode: str = "concat",
                 join_key: str | None = None):
        if mode not in ("concat", "join"):
            raise ValueError("mode must be 'concat' or 'join'")
        if mode == "join" and join_key is None:
            raise ValueError("join mode requires join_key")
        self._sources = dict(sources)
        self._mode = mode
        self._join_key = join_key

    def all_ids(self) -> Sequence[str]:
        if self._mode == "concat":
            return [f"{tag}:{pid}" for tag, s in self._sources.items() for pid in s.all_ids()]
        base_tag = next(iter(self._sources))                      # first source owns the id set
        return list(self._sources[base_tag].all_ids())

    def get(self, pid: str) -> Persona:
        if self._mode == "concat":
            tag, real = pid.split(":", 1)
            p = self._sources[tag].get(real)
            return Persona(pid=pid, attrs={**p.attrs, "_source": tag})
        # join: merge attrs from every source that has a row with the same join_key value
        base_tag = next(iter(self._sources))
        base = self._sources[base_tag].get(pid)
        key = base.attrs.get(self._join_key)
        merged = dict(base.attrs)
        for tag, s in self._sources.items():
            if tag == base_tag:
                continue
            for other_id in s.all_ids():                          # small corpora; index upstream for scale
                op = s.get(other_id)
                if op.attrs.get(self._join_key) == key:
                    merged.update({f"{tag}.{k}": v for k, v in op.attrs.items()})
                    break
        return Persona(pid=pid, attrs=merged)


def sample_disjoint(
    source: PersonaSource,
    n: int,
    *,
    study: str,
    phase: str = "confirmatory",
    dev_ids: Iterable[str] = (),
) -> list[Persona]:
    """Draw `n` confirmatory personas PROVABLY disjoint from all dev/calibration ids.

    The engine's integrity rule: a distinct seed ALONE is insufficient (chance collisions
    happen) — dev ids must be EXPLICITLY excluded. The coordinator independently reproduces
    the empty intersection from (source, study, phase, dev_ids) before any batch runs.
    """
    dev = set(map(str, dev_ids))
    draw = source.sample(n, seed_key=f"{study}/{phase}", exclude_ids=dev)
    got = {p.pid for p in draw}
    assert got.isdisjoint(dev), "disjointness violated — confirmatory ∩ dev != ∅"
    return draw


# --------------------------------------------------------------------------------------
# WORKED EXAMPLE — Nemotron-Personas-Singapore. One instance of the interface above; the
# engine has NO hard dependency on it. Swap in any other national/condition corpus, or fuse
# several, without touching the gates, harness, or disjointness machinery.
# --------------------------------------------------------------------------------------
def NemotronSGSource(
    table_path: str,
    *,
    keep: Callable[[Mapping[str, object]], bool] | None = None,
) -> TabularPersonaSource:
    """Load Nemotron-Personas-Singapore as a `PersonaSource` (reference implementation).

    Example — screening-eligible older adults:
        src = NemotronSGSource("nemotron_sg.parquet",
                               keep=lambda r: 50 <= int(r["age"]) <= 75)
        confirmatory = sample_disjoint(src, 1920, study="study_ncd_convert", dev_ids=DEV_352)

    Example — FUSE demographics with a separate attitudes survey:
        fused = FusedPersonaSource(
            {"nemo": NemotronSGSource("nemotron_sg.parquet"),
             "survey": TabularPersonaSource(survey_rows, id_col="resp_id")},
            mode="join", join_key="postal_sector")
    """
    try:
        import pandas as pd  # optional; only needed for the file loader
    except ImportError as e:  # pragma: no cover
        raise ImportError("pandas is required to load a table file; or build "
                          "TabularPersonaSource from any dict-row iterable") from e
    df = pd.read_parquet(table_path) if table_path.endswith(".parquet") else pd.read_csv(table_path)
    return TabularPersonaSource(
        df.to_dict("records"),
        id_col="persona_id" if "persona_id" in df.columns else df.columns[0],
        keep=keep,
    )
