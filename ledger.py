"""Decision Ledger — a traceable record of the trade-off decisions the facilitator
forces out of the debate. Each decision says explicitly whose interest it
sacrifices, which is the whole point: no fence-sitting, no "everyone wins".

Serializable (to_list / from_list) so it can live inside a PlanningState snapshot
and be rolled back by the M3.5 branching timeline.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

STATUS_EMOJI = {"Accepted": "✅", "Rejected": "❌", "Revised": "✏️"}


@dataclass
class Decision:
    id: str
    statement: str
    status: str = "Accepted"  # Accepted | Rejected | Revised
    rationale: str = ""
    dependencies: list[str] = field(default_factory=list)
    sacrificed: str = ""  # whose interest is sacrificed/downgraded + why it's worth it
    raised_by: str = ""
    round: int = -1
    source: str = "facilitator"  # facilitator | human

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Decision":
        r = d.get("round", -1)
        try:
            r = int(r)
        except Exception:
            r = -1
        return cls(
            id=str(d.get("id", "")),
            statement=str(d.get("statement", "")),
            status=str(d.get("status", "Accepted")),
            rationale=str(d.get("rationale", "")),
            dependencies=list(d.get("dependencies") or []),
            sacrificed=str(d.get("sacrificed", "")),
            raised_by=str(d.get("raised_by", "")),
            round=r,
            source=str(d.get("source", "facilitator")),
        )

    @property
    def emoji(self) -> str:
        return STATUS_EMOJI.get(self.status, "•")


@dataclass
class DecisionLedger:
    decisions: list[Decision] = field(default_factory=list)

    def next_id(self) -> str:
        return f"D{len(self.decisions) + 1}"

    def add(
        self,
        statement: str,
        status: str = "Accepted",
        rationale: str = "",
        dependencies: list[str] | None = None,
        sacrificed: str = "",
        raised_by: str = "",
        round: int = -1,
        source: str = "facilitator",
    ) -> Decision:
        d = Decision(
            id=self.next_id(),
            statement=statement,
            status=status,
            rationale=rationale,
            dependencies=list(dependencies or []),
            sacrificed=sacrificed,
            raised_by=raised_by,
            round=round,
            source=source,
        )
        self.decisions.append(d)
        return d

    def add_from_dict(self, d: dict, source: str = "facilitator", round: int = -1) -> Decision:
        return self.add(
            statement=str(d.get("statement", "")),
            status=str(d.get("status", "Accepted")),
            rationale=str(d.get("rationale", "")),
            dependencies=list(d.get("dependencies") or []),
            sacrificed=str(d.get("sacrificed", "")),
            raised_by=str(d.get("raised_by", source)),
            round=round,
            source=source,
        )

    def to_list(self) -> list[dict]:
        return [d.to_dict() for d in self.decisions]

    @classmethod
    def from_list(cls, data: list[dict] | None) -> "DecisionLedger":
        lg = cls()
        lg.decisions = [Decision.from_dict(x) for x in (data or [])]
        return lg
