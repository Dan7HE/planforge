"""M5: baseline + evaluation.

Baseline = a single LLM producing the planning docs in ONE pass from just the
idea (no debate, no ledger). An impartial judge then scores BOTH the multi-agent
output and the baseline on the proposal's four criteria — completeness,
consistency, traceability, actionability — so we can show the multi-agent
deliberation actually helps (alongside the divergence curve, which the baseline
lacks entirely).
"""
from __future__ import annotations

from conflict import _parse_json
from llm import LLMClient, build_client

CRITERIA = ["completeness", "consistency", "traceability", "actionability"]

_BASELINE_SYSTEM = "You are a product strategist. Given only a one-line idea, produce planning docs directly in one pass."
_BASELINE_PROMPT = """Idea: "{idea}"

In a SINGLE pass (no debate, no back-and-forth), write three concise planning documents in Markdown, each under its own H2 header:

## Market Requirements Document (MRD)
## Product Requirements Document (PRD)
## Development Milestone Roadmap

Be concrete and specific. This is a baseline — just write directly from the idea."""


def generate_baseline(idea: str, client: LLMClient | None = None, temperature: float = 1.0, max_tokens: int = 2500) -> dict:
    client = client or build_client()
    txt = client.chat(
        system=_BASELINE_SYSTEM,
        messages=[{"role": "user", "content": _BASELINE_PROMPT.format(idea=idea.strip())}],
        temperature=temperature,
        max_tokens=max_tokens,
    ).text
    return {"markdown": txt.strip()}


_JUDGE_SYSTEM = "You are an impartial evaluator of product-planning documents. Favor neither author. Score strictly and consistently."
_JUDGE_PROMPT = """Idea: "{idea}"

Compare two sets of planning docs for the SAME idea:
- Author A = "Multi-agent": produced via a structured multi-stakeholder debate + a decision ledger.
- Author B = "Baseline": a single LLM, one pass.

Score EACH author 0-10 on:
- completeness: coverage of users, requirements, risks, implementation considerations
- consistency: internally consistent goals/scope, no contradictions
- traceability: requirements/decisions are explained and justified (e.g. why-this-not-that)
- actionability: usefulness as a real starting point for building

=== Author A (Multi-agent) ===
{a}

=== Author B (Baseline) ===
{b}

Output ONLY a JSON object (no prose, no code fences):
{{"multi_agent":{{"completeness":0,"consistency":0,"traceability":0,"actionability":0}},
  "baseline":{{"completeness":0,"consistency":0,"traceability":0,"actionability":0}},
  "verdict":"one sentence: which is stronger and why"}}"""


def evaluate(idea: str, multiagent_text: str, baseline_text: str, client: LLMClient | None = None, temperature: float = 1.0, max_tokens: int = 1200) -> dict:
    client = client or build_client()
    prompt = _JUDGE_PROMPT.format(idea=idea.strip(), a=multiagent_text[:6000], b=baseline_text[:6000])
    r = client.chat(
        system=_JUDGE_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
        max_tokens=max_tokens,
    )
    data = _parse_json(r.text) or {}

    def _clean(side: dict) -> dict:
        out = {}
        for c in CRITERIA:
            try:
                out[c] = max(0.0, min(10.0, float(side.get(c, 0))))
            except Exception:
                out[c] = 0.0
        return out

    return {
        "multi_agent": _clean(data.get("multi_agent", {})),
        "baseline": _clean(data.get("baseline", {})),
        "verdict": str(data.get("verdict", "")),
    }
