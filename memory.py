"""Hierarchical memory (from the proposal's design):

- working:  recent discussion snippets (bounded)
- decision: accepted decisions / constraints, injected into later prompts to keep
            the plan self-consistent
- project:  accumulated artifacts (MRD/PRD/Roadmap) — filled in M4

Serializable so it rides inside a PlanningState snapshot and can be rolled back.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class HierarchicalMemory:
    working: list[str] = field(default_factory=list)
    decision: list[str] = field(default_factory=list)
    project: dict = field(default_factory=dict)
    working_cap: int = 12

    def remember(self, snippet: str) -> None:
        self.working.append(snippet)
        if len(self.working) > self.working_cap:
            self.working = self.working[-self.working_cap :]

    def record_decision(self, text: str) -> None:
        if text not in self.decision:
            self.decision.append(text)

    def decisions_context(self) -> str:
        """Formatted block to inject into prompts so agents/facilitator stay consistent."""
        if not self.decision:
            return ""
        return "Accepted decisions & constraints so far:\n" + "\n".join(
            f"- {d}" for d in self.decision
        )

    def to_dict(self) -> dict:
        return {
            "working": self.working,
            "decision": self.decision,
            "project": self.project,
            "working_cap": self.working_cap,
        }

    @classmethod
    def from_dict(cls, d: dict | None) -> "HierarchicalMemory":
        d = d or {}
        m = cls()
        m.working = list(d.get("working") or [])
        m.decision = list(d.get("decision") or [])
        m.project = dict(d.get("project") or {})
        m.working_cap = int(d.get("working_cap", 12))
        return m
