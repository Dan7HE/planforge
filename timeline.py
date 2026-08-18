"""Branching timeline (galgame-style save/load) over PlanningState snapshots.

Each decision point is a Checkpoint that persists the full PlanningState to disk
(runs/<session>/<id>.json). Checkpoints form a DAG: rolling back to a node and
taking a different action (re-roll convergence, or answer HITL differently)
creates a new child = a branch. This lets you explore counterfactual plans like
save-scumming a visual novel.

Node kinds:
- debate:   transcript + per-round divergence (empty ledger) — the fork point for
            alternative convergences.
- converge: facilitator's decisions + escalations — fork point for HITL branches.
- hitl:     decisions after the human answered escalations.
"""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from state import PlanningState

RUNS_DIR = Path(__file__).with_name("runs")


@dataclass
class Checkpoint:
    id: str
    parent_id: str | None
    label: str
    kind: str  # debate | converge | hitl
    phase: str
    created_at: float
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "parent_id": self.parent_id,
            "label": self.label,
            "kind": self.kind,
            "phase": self.phase,
            "created_at": self.created_at,
            "note": self.note,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Checkpoint":
        return cls(
            id=d["id"],
            parent_id=d.get("parent_id"),
            label=d.get("label", ""),
            kind=d.get("kind", "converge"),
            phase=d.get("phase", ""),
            created_at=d.get("created_at", 0.0),
            note=d.get("note", ""),
        )


@dataclass
class Timeline:
    session_id: str
    checkpoints: list[Checkpoint] = field(default_factory=list)
    current_id: str | None = None

    @classmethod
    def new(cls) -> "Timeline":
        return cls(session_id=uuid.uuid4().hex[:8])

    @property
    def dir(self) -> Path:
        p = RUNS_DIR / self.session_id
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _state_path(self, cid: str) -> Path:
        return self.dir / f"{cid}.json"

    def next_id(self) -> str:
        return f"C{len(self.checkpoints) + 1}"

    def add(
        self,
        state: PlanningState,
        label: str,
        kind: str,
        parent_id: str | None = "__current__",
        note: str = "",
    ) -> Checkpoint:
        if parent_id == "__current__":
            parent_id = self.current_id
        cid = self.next_id()
        cp = Checkpoint(cid, parent_id, label, kind, state.phase, time.time(), note)
        self.checkpoints.append(cp)
        state.save(self._state_path(cid))  # full snapshot to disk
        self.current_id = cid
        self.save()
        return cp

    def load_state(self, cid: str) -> PlanningState:
        return PlanningState.load(self._state_path(cid))

    def resave_current(self, state: PlanningState) -> None:
        """Overwrite the current checkpoint's snapshot (e.g. after generating docs)."""
        if self.current_id:
            state.save(self._state_path(self.current_id))

    def get(self, cid: str) -> Checkpoint | None:
        return next((c for c in self.checkpoints if c.id == cid), None)

    def children(self, cid: str) -> list[Checkpoint]:
        return [c for c in self.checkpoints if c.parent_id == cid]

    def debate_ancestor(self, cid: str | None) -> str | None:
        """Walk up to the nearest debate node (the fork point for convergences)."""
        c = self.get(cid) if cid else None
        while c and c.kind != "debate" and c.parent_id:
            c = self.get(c.parent_id)
        return c.id if c else cid

    def save(self) -> None:
        meta = {
            "session_id": self.session_id,
            "current_id": self.current_id,
            "checkpoints": [c.to_dict() for c in self.checkpoints],
        }
        (self.dir / "timeline.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))

    @classmethod
    def load(cls, session_id: str) -> "Timeline":
        meta = json.loads((RUNS_DIR / session_id / "timeline.json").read_text())
        tl = cls(session_id=meta["session_id"], current_id=meta.get("current_id"))
        tl.checkpoints = [Checkpoint.from_dict(c) for c in meta.get("checkpoints", [])]
        return tl
