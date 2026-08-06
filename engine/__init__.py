"""
hypothesis-engine — reusable, standalone components of the AgentSociety² adversarially-
gated hypothesis engine.

This package is the *dataset-agnostic, platform-independent* core: the persona
substrate, the integrity utilities (disjointness, drift-guard, reasoning-off), and
the vendor-agnostic adversarial gate panel. It documents and packages the METHOD; it
is NOT a turnkey clone of the whole simulation platform. The confirmatory-run harness
(Ray, PersonAgent, group_engine) lives in the underlying AgentSociety² platform and is
referenced, not reimplemented here. See the repo README for the honest scope split.
"""
from __future__ import annotations

import importlib
from typing import Any

__all__ = ["personas", "disjoint", "driftguard", "reasoning_off", "gate_panel", "answer_parser"]
__version__ = "0.1.0"


def __getattr__(name: str) -> Any:
    # Lazy submodule import: `import engine; engine.gate_panel` works, but running a
    # submodule as a script (`python -m engine.disjoint`) does NOT trigger an eager
    # re-import of every sibling (which would emit a runpy RuntimeWarning).
    if name in __all__:
        return importlib.import_module(f"{__name__}.{name}")
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
