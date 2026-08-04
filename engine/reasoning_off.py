"""
Patch #7 — force a reasoning-capable local model to answer WITHOUT chain-of-thought.

WHY THIS EXISTS
---------------
The engine's simulated *subjects* run on a local, reasoning-by-default MoE model
(reference: ``qwen3.6:35b-a3b``) served over an OpenAI-compatible ``/v1`` endpoint
(e.g. ollama). Such models "think" by default: each item burns ~2000 completion
tokens and ~25-33 s — catastrophic for a K-block x M-member batch, AND wrong for the
science: a survey population answers fast and non-deliberatively, not with a visible
chain of thought. We need subjects to respond like a *population*, not like a
reasoning agent.

THE ONLY KNOB THAT WORKS ON ``/v1``
-----------------------------------
On an OpenAI-compatible ``/v1`` chat-completions endpoint, the ONLY reliable way to
turn thinking off is to inject ``reasoning_effort: "none"`` into the request's
``extra_body`` (which the OpenAI client / litellm forward verbatim to the server).

These do NOT work (verified):
  * ``think: false``                  -> still reasons
  * ``enable_thinking: false``        -> still reasons
  * ``reasoning_effort: "low"``       -> still reasons
  * a TOP-LEVEL ``reasoning_effort=`` kwarg -> litellm's openai provider REJECTS it
    (``UnsupportedParamsError``); it MUST ride inside ``extra_body``.

Scope: apply this to the *local subject* calls only. A cloud coder/auditor model on
``api.openai.com`` must NOT get this knob.

VERIFICATION
------------
With the knob on, subject replies drop to ~29-40 completion tokens/item, parse
cleanly, and contain zero ``<think>`` tags. ``count_think_tags(text)`` is the cheap
post-hoc check — the integrity target is **0** across sampled traces.

This module is intentionally dependency-light: no network, no SDK import. It just
produces the ``extra_body`` payload and merges it into your chat-completion kwargs.
"""
from __future__ import annotations

from typing import Any


def nonreasoning_extra_body() -> dict[str, Any]:
    """The single load-bearing payload: the ONLY thing that turns thinking off on ``/v1``.

    Pass this as (or merge it into) the ``extra_body`` of an OpenAI-compatible
    chat-completion call for a local reasoning-by-default subject model.
    """
    return {"reasoning_effort": "none"}


def chat_kwargs(**kw: Any) -> dict[str, Any]:
    """Merge the non-reasoning switch into chat-completion kwargs, non-destructively.

    Any ``extra_body`` you already pass is preserved; the ``reasoning_effort: "none"``
    key is added (and wins) so the call is guaranteed non-reasoning.

    Example (OpenAI python client against a local ``/v1``)::

        from openai import OpenAI
        from engine.reasoning_off import chat_kwargs

        client = OpenAI(base_url="http://127.0.0.1:11434/v1", api_key="ollama-local")
        resp = client.chat.completions.create(**chat_kwargs(
            model="qwen3.6:35b-a3b",
            messages=[{"role": "user", "content": persona_prompt}],
        ))

    Note: do NOT pass a TOP-LEVEL ``reasoning_effort`` — that is rejected on ``/v1``.
    This helper deliberately routes it through ``extra_body`` only.
    """
    extra = dict(kw.get("extra_body") or {})
    extra.update(nonreasoning_extra_body())   # our switch wins over any prior value
    kw["extra_body"] = extra
    return kw


def count_think_tags(text: str) -> int:
    """Count ``<think>`` occurrences in a model reply. Verification hook: target 0.

    A non-zero count means the reasoning trace leaked through — the subject did NOT
    answer like a survey population, and the batch's reasoning-off invariant is
    violated. Coordinators sample subject traces and assert this is 0.
    """
    if not text:
        return 0
    return text.count("<think>")


if __name__ == "__main__":  # tiny self-check / demo
    import json

    print("nonreasoning_extra_body() ->", json.dumps(nonreasoning_extra_body()))
    demo = chat_kwargs(model="qwen3.6:35b-a3b", messages=[{"role": "user", "content": "hi"}])
    print("chat_kwargs(...).extra_body ->", json.dumps(demo["extra_body"]))
    assert demo["extra_body"] == {"reasoning_effort": "none"}
    assert count_think_tags("<think>deliberating</think> answer") == 1
    assert count_think_tags("clean population-style answer") == 0
    print("count_think_tags OK (target across a real batch: 0)")
