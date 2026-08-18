"""PlanningState — the single serializable snapshot of everything that matters.

This is the unit the M3.5 branching timeline will checkpoint and roll back:
idea + full transcript + per-round divergence + Decision Ledger + hierarchical
memory + open human escalations + a phase marker. Artifacts (MRD/PRD/Roadmap)
join in M4 via memory.project.

Everything round-trips through to_dict / from_dict / save / load.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

from conflict import DivergenceReport
from ledger import DecisionLedger
from memory import HierarchicalMemory
from orchestrator import RoundResult, Turn


@dataclass
class Escalation:
    id: str
    question: str
    why: str = ""
    answer: str | None = None

    def to_dict(self) -> dict:
        return {"id": self.id, "question": self.question, "why": self.why, "answer": self.answer}

    @classmethod
    def from_dict(cls, d: dict) -> "Escalation":
        return cls(
            id=str(d.get("id", "")),
            question=str(d.get("question", "")),
            why=str(d.get("why", "")),
            answer=d.get("answer"),
        )


def _turn_from_dict(d: dict) -> Turn:
    return Turn(
        agent_key=d["agent_key"],
        agent_name=d["agent_name"],
        emoji=d["emoji"],
        round=int(d["round"]),
        phase=d["phase"],
        content=d["content"],
    )


def _div_from_dict(d: dict | None) -> DivergenceReport | None:
    if not d:
        return None
    return DivergenceReport(
        score=float(d.get("score", 0.5)),
        sycophantic=bool(d.get("sycophantic", False)),
        axes=list(d.get("axes") or []),
        notes=str(d.get("notes", "")),
        raw=str(d.get("raw", "")),
    )


def _round_from_dict(d: dict) -> RoundResult:
    return RoundResult(
        index=int(d["index"]),
        turns=[_turn_from_dict(t) for t in d.get("turns", [])],
        divergence=_div_from_dict(d.get("divergence")),
        provocations=list(d.get("provocations") or []),
        fake_consensus=bool(d.get("fake_consensus", False)),
    )


@dataclass
class PlanningState:
    idea: str
    transcript: list = field(default_factory=list)   # list[Turn]
    rounds: list = field(default_factory=list)        # list[RoundResult]
    ledger: DecisionLedger = field(default_factory=DecisionLedger)
    memory: HierarchicalMemory = field(default_factory=HierarchicalMemory)
    escalations: list = field(default_factory=list)   # list[Escalation]
    phase: str = "idle"  # idle | debated | await_hitl | done

    def to_dict(self) -> dict:
        return {
            "idea": self.idea,
            "transcript": [asdict(t) for t in self.transcript],
            "rounds": [asdict(r) for r in self.rounds],
            "ledger": self.ledger.to_list(),
            "memory": self.memory.to_dict(),
            "escalations": [e.to_dict() for e in self.escalations],
            "phase": self.phase,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "PlanningState":
        st = cls(idea=str(d.get("idea", "")))
        st.transcript = [_turn_from_dict(t) for t in d.get("transcript", [])]
        st.rounds = [_round_from_dict(r) for r in d.get("rounds", [])]
        st.ledger = DecisionLedger.from_list(d.get("ledger"))
        st.memory = HierarchicalMemory.from_dict(d.get("memory"))
        st.escalations = [Escalation.from_dict(e) for e in d.get("escalations", [])]
        st.phase = str(d.get("phase", "idle"))
        return st

    def save(self, path: str | Path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2))

    @classmethod
    def load(cls, path: str | Path) -> "PlanningState":
        return cls.from_dict(json.loads(Path(path).read_text()))
