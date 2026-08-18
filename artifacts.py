"""M4: generate MRD / PRD / Roadmap from the Decision Ledger + debate.

Each document is generated so it stays CONSISTENT with the accepted decisions
(and cites their IDs), and each ends with a Mermaid diagram (flowchart / gantt).
Results are stored in state.memory.project so they ride inside the snapshot and
can be rolled back with the M3.5 timeline.
"""
from __future__ import annotations

import re

from llm import LLMClient, build_client

MERMAID_SEP = "===MERMAID==="

# kind -> (title, section guidance, diagram instruction)
DOC_SPECS = {
    "mrd": (
        "Market Requirements Document (MRD)",
        "## Problem & Opportunity\n## Target Market & Users\n## User Pain Points\n## Competitive Landscape\n## Market Opportunity & Positioning",
        "a Mermaid `flowchart TD` of the target user's journey from pain to value",
    ),
    "prd": (
        "Product Requirements Document (PRD)",
        "## Problem\n## Target Users\n## Core Features (MVP)\n## Explicitly Cut (out of scope)\n## Success Metrics\n## Scope Boundaries",
        "a Mermaid `flowchart TD` of the core MVP product/user flow",
    ),
    "roadmap": (
        "Development Milestone Roadmap",
        "Cover 3-4 milestones. For EACH milestone: a one-line goal, then a Markdown table of its sprints "
        "with columns `Sprint | Goal | Key tasks | Est (weeks) | Depends on | Deliverable`.",
        "a Mermaid `gantt` chart: first line `dateFormat YYYY-MM-DD`, a `section` per milestone, "
        "and one task per sprint like `Sprint 1 :2026-01-06, 2w` (pick a plausible start date and week durations)",
    ),
}

_DOC_TEMPLATE = """You are a senior product strategist. Using the idea and the ACCEPTED decisions below, write a concise {title}.
The document MUST stay consistent with the decisions; cite decision IDs like (D3) where a section follows from one.

Idea: "{idea}"

Decisions (authoritative):
{decisions}

Key stakeholder positions:
{digest}

Write in GitHub-flavored Markdown with these sections:
{sections}

Be tight and concrete — no fluff. Then output a line with EXACTLY:
{sep}
followed by {diagram}. Use valid Mermaid: node labels in double quotes, NO parentheses/brackets/semicolons inside labels, keep it under ~12 nodes."""


def _decisions_block(ledger) -> str:
    out = []
    for d in ledger.decisions:
        line = f"[{d.id}] ({d.status}) {d.statement}"
        if d.sacrificed:
            line += f"  — sacrificed: {d.sacrificed}"
        out.append(line)
    return "\n".join(out) or "(no decisions)"


def _digest(transcript, per: int = 240) -> str:
    latest = {}
    for t in transcript:
        latest[t.agent_key] = t
    return "\n".join(f"[{t.agent_name}] {t.content[:per]}" for t in latest.values())


def _split_doc(text: str) -> tuple[str, str]:
    if MERMAID_SEP in text:
        md, _, rest = text.partition(MERMAID_SEP)
        mermaid = rest.strip()
        mermaid = re.sub(r"^```(?:mermaid)?\s*", "", mermaid)
        mermaid = re.sub(r"\s*```$", "", mermaid).strip()
        return md.strip(), mermaid
    return text.strip(), ""


def generate_document(kind: str, state, client: LLMClient, temperature: float = 1.0, max_tokens: int = 2200) -> dict:
    title, sections, diagram = DOC_SPECS[kind]
    prompt = _DOC_TEMPLATE.format(
        title=title,
        idea=state.idea.strip(),
        decisions=_decisions_block(state.ledger),
        digest=_digest(state.transcript),
        sections=sections,
        sep=MERMAID_SEP,
        diagram=diagram,
    )
    text = client.chat(
        system="You write crisp, decision-consistent product documents.",
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
        max_tokens=max_tokens,
    ).text
    md, mermaid = _split_doc(text)
    return {"markdown": md, "mermaid": mermaid}


def generate_documents(state, client: LLMClient | None = None, temperature: float = 1.0) -> dict:
    """Generate MRD, PRD, Roadmap and store them in state.memory.project."""
    client = client or build_client()
    for kind in ("mrd", "prd", "roadmap"):
        state.memory.project[kind] = generate_document(kind, state, client, temperature)
    return state.memory.project
