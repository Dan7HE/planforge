"""Discussion orchestrator.

Round 0: independent proposals (each agent sees only the idea — avoids anchoring).
Rounds 1..N: critique & defend — each agent sees everyone's latest position and
MUST challenge at least one claim + defend its own interest. After each round we
score divergence; if it's fake consensus, the NEXT round gets adversarial
stress tests injected. (Facilitator convergence + Decision Ledger come in M3.)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from agents import AGENTS_BY_KEY, FACILITATOR, STAKEHOLDERS
from conflict import DivergenceReport, _parse_json, pick_provocations, score_divergence
from llm import LLMClient, build_client


@dataclass
class Turn:
    agent_key: str
    agent_name: str
    emoji: str
    round: int
    phase: str  # "propose" | "critique" | "resolve"
    content: str


@dataclass
class RoundResult:
    index: int
    turns: list[Turn]
    divergence: DivergenceReport | None
    provocations: list[str] = field(default_factory=list)
    fake_consensus: bool = False


ROUND0_INSTRUCTION = """This is Round 0 of the discussion: **independent proposal**.
You have NOT seen anyone else's views yet. For the product idea below, reasoning only from your role's interest, give:

1. **What I care about most**: the 2-4 most critical points this idea raises for your interest.
2. **Non-negotiables**: what must exist / absolutely cannot be missing, in your view.
3. **Conflicts I foresee**: which role you expect to clash with, on what, and why.

Use short bullet points. Keep your WHOLE answer under ~130 words.

Product idea:
"{idea}\""""

DEBATE_TEMPLATE = """This is Round {r} of the debate on the idea:
"{idea}"

Other stakeholders' latest positions:
{positions}
{provocations_block}
Your task this round:
1. **Challenge**: pick at least ONE specific claim above (name the person, quote/paraphrase it) and argue why it's wrong or dangerous for your interest.
2. **Defend**: briefly restate the non-negotiables of yours that are under threat.
3. **Trade-off**: name one concession you'd accept, and one you refuse.

Stay in character. Be specific and concrete — use bullets. Do NOT repeat your earlier round verbatim; advance the argument. Keep your WHOLE answer under ~130 words."""


OnRoundStart = Callable[[int, list], None]
OnTurn = Callable[[Turn], None]
OnRoundEnd = Callable[[RoundResult], None]


def _ask(client: LLMClient, system: str, prompt: str, temperature: float, max_tokens: int) -> str:
    return client.chat(
        system=system,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
        max_tokens=max_tokens,
    ).text.strip()


def _truncate(s: str, n: int) -> str:
    s = s.strip()
    return s if len(s) <= n else s[:n].rstrip() + " …"


def _latest_positions(transcript: list[Turn], exclude_key: str, current_round: int) -> list[Turn]:
    """Each other stakeholder's most recent statement from before the current round."""
    latest: dict[str, Turn] = {}
    for t in transcript:
        if t.agent_key == exclude_key or t.round >= current_round:
            continue
        latest[t.agent_key] = t
    return [latest[a.key] for a in STAKEHOLDERS if a.key in latest]


def _debate_prompt(idea: str, r: int, positions: list[Turn], provs: list[str]) -> str:
    pos_txt = "\n\n".join(
        f"[{p.agent_name}] ({AGENTS_BY_KEY[p.agent_key].interest}): {_truncate(p.content, 900)}"
        for p in positions
    )
    prov_block = ""
    if provs:
        prov_block = (
            "\n⚡ The facilitator injects these stress tests. You MUST address the ones "
            "touching your interest:\n" + "\n".join(f"- {p}" for p in provs) + "\n"
        )
    return DEBATE_TEMPLATE.format(r=r, idea=idea.strip(), positions=pos_txt, provocations_block=prov_block)


def _is_fake(div: DivergenceReport | None, threshold: float) -> bool:
    return bool(div and (div.score < threshold or div.sycophantic))


def run_debate(
    idea: str,
    max_debate_rounds: int = 3,
    client: LLMClient | None = None,
    on_round_start: OnRoundStart | None = None,
    on_turn: OnTurn | None = None,
    on_round_end: OnRoundEnd | None = None,
    temperature: float = 1.0,
    max_tokens: int = 2500,
    fake_consensus_threshold: float = 0.4,
    early_stop: bool = True,
    resolved_threshold: float = 0.3,
) -> list[RoundResult]:
    """Round 0 (independent) + up to `max_debate_rounds` rounds of critique/defend.
    Divergence is scored each round; fake consensus injects stress tests. If real
    conflict was reached and then resolved (divergence drops low, not sycophantic),
    stops early. Calls are sequential (this proxy throttles concurrency)."""
    client = client or build_client()
    transcript: list[Turn] = []
    rounds: list[RoundResult] = []

    # --- Round 0: independent proposals ---
    if on_round_start:
        on_round_start(0, [])
    r0: list[Turn] = []
    r0_prompt = ROUND0_INSTRUCTION.format(idea=idea.strip())
    for a in STAKEHOLDERS:
        content = _ask(client, a.system, r0_prompt, temperature, max_tokens)
        turn = Turn(a.key, a.name, a.emoji, 0, "propose", content)
        r0.append(turn)
        transcript.append(turn)
        if on_turn:
            on_turn(turn)
    div = score_divergence(idea, r0, client, 0, temperature)
    rr = RoundResult(0, r0, div, [], _is_fake(div, fake_consensus_threshold))
    rounds.append(rr)
    if on_round_end:
        on_round_end(rr)
    peak = div.score

    # --- Rounds 1..N: critique & defend (stop early once real conflict resolves) ---
    for r in range(1, max_debate_rounds + 1):
        provs = pick_provocations(r) if rounds[-1].fake_consensus else []
        if on_round_start:
            on_round_start(r, provs)
        r_turns: list[Turn] = []
        for a in STAKEHOLDERS:
            positions = _latest_positions(transcript, a.key, r)
            prompt = _debate_prompt(idea, r, positions, provs)
            content = _ask(client, a.system, prompt, temperature, max_tokens)
            turn = Turn(a.key, a.name, a.emoji, r, "critique", content)
            r_turns.append(turn)
            transcript.append(turn)
            if on_turn:
                on_turn(turn)
        div = score_divergence(idea, r_turns, client, r, temperature)
        rr = RoundResult(r, r_turns, div, provs, _is_fake(div, fake_consensus_threshold))
        rounds.append(rr)
        if on_round_end:
            on_round_end(rr)
        peak = max(peak, div.score)
        if early_stop and r >= 2 and peak >= 0.5 and div.score < resolved_threshold and not div.sycophantic:
            break

    return rounds


# --------------------------------------------------------------------------
# M3: facilitator convergence + human-in-the-loop escalation
# --------------------------------------------------------------------------

FACILITATOR_CONVERGE_PROMPT = """The debate below is on the idea:
"{idea}"

Latest position of each stakeholder:
{positions}

Conflict axes surfaced during the debate:
{axes}
{memory}
As the facilitator, FORCE convergence. Turn the conflicts into explicit trade-off DECISIONS — do not fence-sit, do not pretend everyone wins. For each decision, name whose interest it sacrifices or downgrades and why that's worth it.

Then list ESCALATIONS: choices you must NOT make alone because they depend on business priority, budget, or target-market calls only a human owner can set.

Keep each rationale and each sacrificed field to ONE sentence. At most 6 decisions and 4 escalations.

Output ONLY a JSON object (no prose, no code fences):
{{
  "decisions": [
    {{"statement": "<the decision, concrete>", "status": "Accepted|Rejected|Revised", "rationale": "<why>", "sacrificed": "<whose interest is downgraded + why worth it>", "dependencies": ["<other decision statement or label>"], "raised_by": "CEO|Product Manager|Customer|Senior Engineer|facilitator"}}
  ],
  "escalations": [
    {{"question": "<the open question for the human owner>", "why": "<why it can't be auto-resolved>"}}
  ]
}}"""

FACILITATOR_FINALIZE_PROMPT = """Earlier you flagged open questions that needed a human decision on the idea:
"{idea}"

The human owner answered:
{qa}

Decisions already on record:
{prior}
{memory}
Now finalize. Output the NEW or REVISED decisions that follow from these answers, as JSON ("decisions" only, no escalations). Keep fields to one sentence; at most 6 decisions:
{{
  "decisions": [
    {{"statement": "...", "status": "Accepted|Rejected|Revised", "rationale": "...", "sacrificed": "...", "dependencies": ["..."], "raised_by": "human|facilitator"}}
  ]
}}"""


def _all_latest_positions(transcript: list[Turn]) -> list[Turn]:
    last = max((t.round for t in transcript), default=0)
    return _latest_positions(transcript, exclude_key="", current_round=last + 1)


def converge(
    idea: str,
    transcript: list[Turn],
    rounds: list[RoundResult],
    client: LLMClient | None = None,
    memory_context: str = "",
    temperature: float = 1.0,
    max_tokens: int = 3000,
) -> tuple[list[dict], list[dict]]:
    """Facilitator forces trade-off decisions and flags human escalations.
    Returns (decisions, escalations) as raw dicts; the caller writes them into the ledger."""
    client = client or build_client()
    positions = _all_latest_positions(transcript)
    pos_txt = "\n\n".join(f"[{p.agent_name}] {_truncate(p.content, 900)}" for p in positions)
    axes: list[dict] = []
    for rr in rounds:
        if rr.divergence:
            axes.extend(rr.divergence.axes)
    axes_txt = "\n".join(f"- {a.get('topic')}: {a.get('sides')}" for a in axes) or "(none extracted)"
    mem_block = f"\n{memory_context}\n" if memory_context else "\n"
    prompt = FACILITATOR_CONVERGE_PROMPT.format(
        idea=idea.strip(), positions=pos_txt, axes=axes_txt, memory=mem_block
    )
    r = client.chat(
        system=FACILITATOR.system,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
        max_tokens=max_tokens,
    )
    data = _parse_json(r.text) or {}
    decisions = data.get("decisions") or []
    escalations = data.get("escalations") or []
    return (
        decisions if isinstance(decisions, list) else [],
        escalations if isinstance(escalations, list) else [],
    )


def finalize_with_human(
    idea: str,
    escalations_with_answers: list[dict],
    prior_decisions: list[dict],
    client: LLMClient | None = None,
    memory_context: str = "",
    temperature: float = 1.0,
    max_tokens: int = 2500,
) -> list[dict]:
    """After the human answers escalations, facilitator finalizes new/revised decisions."""
    client = client or build_client()
    qa = "\n".join(
        f"Q: {e.get('question','')}\nA: {e.get('answer','') or '(no answer)'}"
        for e in escalations_with_answers
    )
    prior = "\n".join(f"- [{d.get('status')}] {d.get('statement')}" for d in prior_decisions) or "(none)"
    mem_block = f"\n{memory_context}\n" if memory_context else "\n"
    prompt = FACILITATOR_FINALIZE_PROMPT.format(idea=idea.strip(), qa=qa, prior=prior, memory=mem_block)
    r = client.chat(
        system=FACILITATOR.system,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
        max_tokens=max_tokens,
    )
    data = _parse_json(r.text) or {}
    decisions = data.get("decisions") or []
    return decisions if isinstance(decisions, list) else []
