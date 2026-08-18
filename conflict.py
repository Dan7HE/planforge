"""Divergence scoring — the anti-sycophancy core.

After each round we ask an impartial judge LLM how much GENUINE, substantive
disagreement exists (0=full agreement/sycophantic, 1=sharp irreconcilable
conflict). If divergence is too low (or the judge flags sycophancy), the
orchestrator treats it as *fake consensus* and injects adversarial stress tests
to force the stakeholders to actually clash.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from llm import LLMClient, build_client

if TYPE_CHECKING:
    from orchestrator import Turn


JUDGE_SYSTEM = """You are an impartial debate analyst. You never take sides.
Given stakeholder statements from one round of a product-planning debate, assess how much GENUINE, SUBSTANTIVE disagreement exists — not surface politeness, not people talking past each other, but real clashes over trade-offs (scope, priorities, cost, feasibility, who the product is even for).

Be skeptical of fake consensus: if everyone is agreeing or hedging without defending conflicting interests, divergence is LOW even when the text is long and confident."""

JUDGE_PROMPT = """Idea: "{idea}"

Round {r} statements:
{statements}

Rate the debate and output ONLY a JSON object (no prose, no code fences):
{{
  "divergence": <float 0.0-1.0>,
  "sycophantic": <true if agents mostly agree/hedge without defending conflicting interests>,
  "axes": [{{"topic": "<short label>", "sides": "<who wants what, vs whom>"}}],
  "notes": "<one sentence>"
}}"""


@dataclass
class DivergenceReport:
    score: float
    sycophantic: bool
    axes: list[dict] = field(default_factory=list)
    notes: str = ""
    raw: str = ""


def _parse_json(text: str) -> dict | None:
    """Extract the first balanced top-level JSON object (robust to surrounding
    prose/code fences and to trailing text after the object)."""
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_str = False
    esc = False
    end = None
    for i in range(start, len(text)):
        c = text[i]
        if in_str:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    end = i
                    break
    blob = text[start : end + 1] if end is not None else text[start:]
    try:
        return json.loads(blob)
    except Exception:
        try:  # tolerate trailing commas
            return json.loads(re.sub(r",\s*([}\]])", r"\1", blob))
        except Exception:
            return None


def score_divergence(
    idea: str,
    turns: "list[Turn]",
    client: LLMClient | None = None,
    round_index: int = 0,
    temperature: float = 1.0,
    max_tokens: int = 1500,
) -> DivergenceReport:
    client = client or build_client()
    statements = "\n\n".join(f"[{t.agent_name}] {t.content}" for t in turns)
    prompt = JUDGE_PROMPT.format(idea=idea.strip(), r=round_index, statements=statements)
    r = client.chat(
        system=JUDGE_SYSTEM,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
        max_tokens=max_tokens,
    )
    data = _parse_json(r.text) or {}
    try:
        score = float(data.get("divergence", 0.5))
    except Exception:
        score = 0.5
    score = max(0.0, min(1.0, score))
    axes = data.get("axes")
    return DivergenceReport(
        score=score,
        sycophantic=bool(data.get("sycophantic", False)),
        axes=axes if isinstance(axes, list) else [],
        notes=str(data.get("notes", "")),
        raw=r.text,
    )


# Adversarial provocations injected when fake consensus is detected.
PROVOCATIONS = [
    "Budget just got cut in half. What is the first thing you cut, and who fights that cut?",
    "A well-funded competitor ships exactly this next month. Why does anyone still choose us?",
    "Real users tried it and shrugged — 'nice, but I won't switch.' What was missing?",
    "The timeline just doubled. What do you refuse to ship without, even if it's late?",
    "Legal/compliance says your core data source is off-limits. Now what?",
]


def pick_provocations(round_index: int, n: int = 2) -> list[str]:
    """Rotate through the bank so different rounds get different stress tests."""
    if not PROVOCATIONS:
        return []
    start = ((round_index - 1) * n) % len(PROVOCATIONS)
    return [PROVOCATIONS[(start + i) % len(PROVOCATIONS)] for i in range(min(n, len(PROVOCATIONS)))]
