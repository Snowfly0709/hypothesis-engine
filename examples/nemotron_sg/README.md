# Worked example — Nemotron-Personas-Singapore

This shows how to wire a real persona corpus into the engine and draw a
confirmatory set that is **provably disjoint** from your development/tuning ids.

> **Nemotron-Personas-Singapore is ONE example source, not a dependency.** It is one
> instance of the `PersonaSource` interface in [`engine/personas.py`](../../engine/personas.py).
> The same interface admits *any* tabular persona dataset — another national or
> condition-specific corpus — or a `FusedPersonaSource` that draws from **several**
> datasets at once (e.g. demographics from a synthetic-persona table joined with
> attitudes from a survey). The integrity invariants (disjointness, dev-exclusion,
> seed-pinning) operate on the abstract source, so they hold regardless of which
> dataset(s) back it.

## Screening-eligible older adults

```python
from engine.personas import NemotronSGSource, sample_disjoint
from engine.disjoint import verify_disjoint

# 1. Load the corpus behind the PersonaSource interface, with a STANDING FILTER that
#    defines the target subpopulation (here: screening-eligible older adults, 50-75).
#    `keep` runs once at load; every downstream id is already eligible.
src = NemotronSGSource(
    "nemotron_sg.parquet",                       # your local corpus (kept out of git)
    keep=lambda r: 50 <= int(r["age"]) <= 75,
)

# 2. The ids you used during development / calibration / tuning. These MUST be excluded
#    from the confirmatory frame — a distinct seed alone does NOT prevent overlap.
DEV_IDS = load_dev_ids("dev_352.txt")            # e.g. 352 personas seen during tuning

# 3. Draw the confirmatory set, PROVABLY disjoint from DEV_IDS. `sample_disjoint`
#    passes exclude_ids into a deterministic, seed-pinned draw, so the intersection is
#    empty BY CONSTRUCTION (not by luck) and reproducible from the pre-registration.
confirmatory = sample_disjoint(
    src,
    n=1920,
    study="study_ncd_convert",
    phase="confirmatory",
    dev_ids=DEV_IDS,
)

# 4. Belt-and-braces: assert the empty intersection yourself. The coordinator will
#    reproduce this independently, in a fresh process, before releasing the batch.
conf_ids = [p.pid for p in confirmatory]
overlap = verify_disjoint(conf_ids, DEV_IDS)
assert overlap == set(), f"disjointness violated: {sorted(overlap)}"
```

The coordinator's independent check can also be run from the CLI:

```bash
# write conf_ids and DEV_IDS to files (one id per line), then:
python -m engine.disjoint --confirmatory conf_ids.txt --dev dev_352.txt
# exit 0 iff confirmatory ∩ dev = ∅
```

## Fusing several datasets

To enrich the demographics table with a separate attitudes survey, join on a shared
key — one persona then carries fields from both corpora:

```python
from engine.personas import NemotronSGSource, TabularPersonaSource, FusedPersonaSource

fused = FusedPersonaSource(
    {
        "nemo":   NemotronSGSource("nemotron_sg.parquet"),
        "survey": TabularPersonaSource(survey_rows, id_col="resp_id"),
    },
    mode="join",
    join_key="postal_sector",
)
# `fused` is itself a PersonaSource — sample_disjoint / verify_disjoint work unchanged.
```

## Notes

- The corpus file itself is **not** shipped in this repo (it is gitignored). Obtain
  Nemotron-Personas-Singapore from its own source and place the table locally.
- Column names in the snippet (`age`, `persona_id`, `postal_sector`, `resp_id`) are
  illustrative — map them to your actual corpus via the `keep` predicate, the
  `id_col`, and (if needed) the `attr_map` argument of `TabularPersonaSource`.
- Persona data and subject cognition **stay local** in the reference instantiation
  (subjects run on a local model); nothing about a persona is sent to a cloud service.
