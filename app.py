"""PlanForge — conflict-driven planning generator (Streamlit entry).

M1 independent proposals · M2 debate + divergence + fake-consensus stress tests ·
M3 facilitator convergence → Decision Ledger + HITL · M3.5 branching save/load
timeline · M4 MRD/PRD/Roadmap + diagrams · M5 baseline evaluation.
Run: .venv/bin/streamlit run app.py
"""
from __future__ import annotations

import streamlit as st

import config
import artifacts
import evaluation
from agents import AGENTS_BY_KEY, STAKEHOLDERS
from diagrams import build_ledger_mermaid, build_timeline_mermaid, render_mermaid
from llm import build_client
from orchestrator import RoundResult, Turn, converge, finalize_with_human, run_debate
from state import Escalation, PlanningState
from timeline import Timeline

st.set_page_config(page_title="PlanForge", page_icon="◆", layout="wide")

# ---------------- minimalist theme polish ----------------
st.markdown(
    """
<style>
#MainMenu {visibility:hidden;}
header[data-testid="stHeader"] {background:transparent;}
[data-testid="stToolbar"] {display:none;}
[data-testid="stSidebarCollapsedControl"] {visibility:visible;}
footer {visibility:hidden;}
.block-container {max-width:1060px; padding-top:2.4rem; padding-bottom:5rem;}
h1,h2,h3,h4 {letter-spacing:-0.018em; font-weight:600; color:#1A1A19;}
h1 {font-size:2rem;}
h2 {font-size:1.35rem; margin-top:0.6rem;}
h3 {font-size:1.1rem;}
p, li, .stMarkdown {color:#2B2B29;}
hr {margin:1.4rem 0; border-color:#ECEBE7;}
.stButton>button {border-radius:10px; font-weight:500; padding:0.45rem 1.1rem; border:1px solid #E4E2DD; transition:all .12s ease;}
.stButton>button:hover {border-color:#DA7756; color:#DA7756;}
.stButton>button[kind="primary"] {background:#DA7756; border-color:#DA7756; color:#fff;}
.stButton>button[kind="primary"]:hover {background:#C15F3C; border-color:#C15F3C; color:#fff;}
section[data-testid="stSidebar"] {background:#F7F6F3; border-right:1px solid #ECEBE7;}
section[data-testid="stSidebar"] .block-container {padding-top:1.6rem;}
[data-testid="stChatMessage"] {background:#FBFBFA; border:1px solid #EFEEE9; border-radius:14px; padding:0.5rem 0.95rem; margin-bottom:0.55rem;}
div[data-testid="stVerticalBlockBorderWrapper"] {border-radius:14px;}
[data-testid="stExpander"] details {border-radius:10px; border-color:#ECEBE7;}
[data-testid="stExpander"] summary {font-weight:500;}
.stTabs [data-baseweb="tab-list"] {gap:4px;}
.stTabs [data-baseweb="tab"] {border-radius:8px 8px 0 0;}
[data-testid="stProgress"] > div > div > div {background:#DA7756;}
.pf-sub {color:#8A8578; font-size:0.95rem; margin-top:-0.4rem;}
</style>
""",
    unsafe_allow_html=True,
)

s = config.get_settings()
if "timeline" not in st.session_state:
    st.session_state["timeline"] = Timeline.new()


# ---------------- core: build a converged state from a debate ----------------
def _apply_convergence(base: PlanningState, client) -> PlanningState:
    state = PlanningState(idea=base.idea, transcript=base.transcript, rounds=base.rounds)
    state.memory = base.memory
    decisions, escalations = converge(
        base.idea, base.transcript, base.rounds,
        client=client, memory_context=state.memory.decisions_context(),
    )
    for d in decisions:
        dec = state.ledger.add_from_dict(d, source="facilitator")
        state.memory.record_decision(f"[{dec.status}] {dec.statement}")
    state.escalations = [
        Escalation(id=f"E{i+1}", question=e.get("question", ""), why=e.get("why", ""))
        for i, e in enumerate(escalations)
    ]
    state.phase = "await_hitl" if state.escalations else "done"
    return state


# ---------------- render helpers ----------------
def _md(text: str) -> str:
    """Escape $ so Streamlit doesn't render LLM money/percent text as LaTeX math."""
    return (text or "").replace("$", "\\$")


def _render_round_start(idx: int, provs: list[str]) -> None:
    st.markdown(f"###### Round {idx}")
    if provs:
        st.warning("They're agreeing too easily — pushing back harder:\n" + "\n".join(f"- {p}" for p in provs))


def _render_turn(t: Turn) -> None:
    with st.chat_message(t.agent_name, avatar=t.emoji):
        st.markdown(f"**{t.agent_name}**　·　_{_md(AGENTS_BY_KEY[t.agent_key].interest)}_")
        st.markdown(_md(t.content))


def _render_round_end(rr: RoundResult) -> None:
    d = rr.divergence
    if not d:
        return
    label = f"Disagreement after round {rr.index}: {d.score:.0%}" + ("　⚠️ agreeing too easily" if rr.fake_consensus else "")
    st.progress(d.score, text=label)
    if d.axes or d.notes:
        with st.expander(f"Points of disagreement · round {rr.index}"):
            for ax in d.axes:
                st.markdown(f"- **{_md(str(ax.get('topic', '?')))}** — {_md(str(ax.get('sides', '')))}")
            if d.notes:
                st.caption(_md(d.notes))
    st.write("")


def _render_summary(rounds: list[RoundResult]) -> None:
    scores = [r.divergence.score for r in rounds if r.divergence]
    if len(scores) >= 2:
        st.markdown("###### Disagreement over time")
        st.line_chart({"round": list(range(len(scores))), "disagreement": scores}, x="round", y="disagreement", height=200)


def _render_debate(rounds: list[RoundResult]) -> None:
    st.subheader("Debate")
    for rr in rounds:
        _render_round_start(rr.index, rr.provocations)
        for t in rr.turns:
            _render_turn(t)
        _render_round_end(rr)
    _render_summary(rounds)


def _render_ledger(ledger) -> None:
    st.subheader("Decision Ledger")
    if not ledger.decisions:
        st.info("No decisions yet.")
        return
    for d in ledger.decisions:
        with st.container(border=True):
            st.markdown(f"**{d.id}**　{d.emoji} **{d.status}** — {_md(d.statement)}")
            meta = []
            if d.raised_by:
                meta.append(f"raised by *{d.raised_by}*")
            if d.source == "human":
                meta.append("👤 human")
            if d.dependencies:
                meta.append("deps: " + ", ".join(map(str, d.dependencies)))
            if meta:
                st.caption("　·　".join(meta))
            if d.rationale:
                st.markdown(f"› **Why:** {_md(d.rationale)}")
            if d.sacrificed:
                st.markdown(f"› **⚖️ Sacrificed:** {_md(d.sacrificed)}")


def _render_timeline_panel() -> None:
    """Wide, rendered decision-DAG with rollback / branch controls (main area)."""
    tl: Timeline = st.session_state["timeline"]
    if not tl.checkpoints:
        return
    st.subheader("Timeline")
    render_mermaid(build_timeline_mermaid(tl), height=300)
    labels = {f"{c.id} · {c.kind} · {c.label[:30]}": c.id for c in tl.checkpoints}
    keys = list(labels.keys())
    cur_key = next((k for k, v in labels.items() if v == tl.current_id), keys[-1])
    cols = st.columns([4, 1, 1])
    sel = cols[0].selectbox("Checkpoint", keys, index=keys.index(cur_key), label_visibility="collapsed")
    if cols[1].button("↩ Restore", use_container_width=True):
        cid = labels[sel]
        st.session_state["state"] = tl.load_state(cid)
        tl.current_id = cid
        tl.save()
        st.rerun()
    if cols[2].button("⟳ Try another", use_container_width=True, help="Explore a different outcome from the same debate"):
        did = tl.debate_ancestor(tl.current_id)
        if did:
            try:
                base = tl.load_state(did)
                with st.spinner("Exploring an alternative…"):
                    nb = _apply_convergence(base, build_client(s))
                tl.add(nb, label=f"Alternative · {len(nb.ledger.decisions)} decisions", kind="converge", parent_id=did)
                st.session_state["state"] = nb
                st.rerun()
            except Exception as e:
                st.error(f"{type(e).__name__}: {e}")
    st.divider()


# ---------------- sidebar (config only) ----------------
with st.sidebar:
    st.markdown("### ◆ PlanForge")
    st.markdown('<p class="pf-sub">conflict-driven planning</p>', unsafe_allow_html=True)
    st.write("")
    st.markdown("**Model**")
    st.write(f"`{s.active_model}`")
    key_ok = bool(s.anthropic_api_key if s.provider == "anthropic" else s.openai_api_key)
    st.caption(f"provider `{s.provider}` · api key " + ("✓" if key_ok else "✗ missing"))
    st.write("")
    mode = st.radio(
        "Mode",
        ["Eco", "Casual", "Performance"],
        index=0,
        captions=["3 rounds · fastest", "6 rounds", "up to 10 · stops when resolved"],
    )
    _MODE_ROUNDS = {"Eco": 3, "Casual": 6, "Performance": 10}
    max_rounds = _MODE_ROUNDS[mode]
    with st.expander("The roundtable"):
        for a in STAKEHOLDERS:
            st.markdown(f"{a.emoji} **{a.name}**")
            st.caption(a.interest)


# ---------------- hero ----------------
st.title("Turn one idea into a plan — through conflict")
st.markdown(
    '<p class="pf-sub">Four AI stakeholders debate your idea and turn the trade-offs into a clear, traceable plan.</p>',
    unsafe_allow_html=True,
)
st.write("")
idea = st.text_area("Product idea", value="I want to build an AI-powered stock research platform", height=76, label_visibility="collapsed")
run = st.button("Start planning", type="primary", disabled=not idea.strip())
st.divider()

timeline_ph = st.container()  # filled at the end so it reflects the latest checkpoints


# ---------------- run ----------------
if run:
    st.session_state.pop("state", None)
    tl = st.session_state["timeline"]
    try:
        client = build_client(s)
        st.subheader("Debate")
        rounds = run_debate(
            idea, max_debate_rounds=max_rounds, early_stop=True, client=client,
            on_round_start=_render_round_start, on_turn=_render_turn, on_round_end=_render_round_end,
            temperature=s.temperature, max_tokens=s.max_tokens,
        )
        _render_summary(rounds)
        transcript = [t for rr in rounds for t in rr.turns]
        last_div = rounds[-1].divergence.score if rounds and rounds[-1].divergence else 0.0
        base = PlanningState(idea=idea, transcript=transcript, rounds=rounds)
        for t in transcript:
            base.memory.remember(f"[{t.agent_name} R{t.round}] {t.content[:200]}")
        base.phase = "debated"
        debate_cp = tl.add(base, label=f"Debate · div {last_div:.2f}", kind="debate", parent_id=None)
        with st.spinner("Resolving the conflicts…"):
            state = _apply_convergence(base, client)
        tl.add(state, label=f"Converge · {len(state.ledger.decisions)} decisions", kind="converge", parent_id=debate_cp.id)
        st.session_state["state"] = state
    except Exception as e:
        st.error(f"{type(e).__name__}: {e}")


# ---------------- current state ----------------
state: PlanningState | None = st.session_state.get("state")
if state:
    if not run:
        _render_debate(state.rounds)
    _render_ledger(state.ledger)

    if state.phase == "await_hitl":
        st.subheader("🙋 Human input needed")
        st.caption("These are your calls to make. Answer, then we finalize the plan.")
        with st.form("hitl_form"):
            for e in state.escalations:
                st.markdown(f"**{e.id}. {_md(e.question)}**")
                if e.why:
                    st.caption(_md(e.why))
                st.text_input(f"Answer to {e.id}", key=f"ans_{e.id}")
            submitted = st.form_submit_button("Submit & finalize", type="primary")
        if submitted:
            tl = st.session_state["timeline"]
            for e in state.escalations:
                e.answer = st.session_state.get(f"ans_{e.id}", "")
            with st.spinner("Finalizing with your input…"):
                new_decisions = finalize_with_human(
                    state.idea, [e.to_dict() for e in state.escalations], state.ledger.to_list(),
                    client=build_client(s), memory_context=state.memory.decisions_context(),
                )
            for d in new_decisions:
                dec = state.ledger.add_from_dict(d, source="human")
                state.memory.record_decision(f"[{dec.status}] {dec.statement}")
            _parts = [(e.answer or "").strip()[:24] for e in state.escalations]
            answered = "; ".join(p for p in _parts if p) or "answered"
            state.escalations = []
            state.phase = "done"
            tl.add(state, label=f"HITL · {answered[:28]}", kind="hitl", parent_id=tl.current_id)
            st.session_state["state"] = state
            st.rerun()
    elif state.phase == "done":
        st.success("Plan ready. Restore an earlier point from the Timeline above to try a different path.")
    elif state.phase == "debated":
        st.info("Use **Try another** in the Timeline to explore a different outcome.")

    # ---------------- M4: documents & diagrams ----------------
    if state.ledger.decisions:
        st.divider()
        st.subheader("📄 Documents & Diagrams")
        proj = state.memory.project
        gen_label = "Regenerate MRD / PRD / Roadmap" if proj else "Generate MRD / PRD / Roadmap"
        st.caption("Generated from the decisions above.")
        if st.button(gen_label):
            try:
                with st.spinner("Generating documents from the Decision Ledger…"):
                    artifacts.generate_documents(state, client=build_client(s))
                st.session_state["timeline"].resave_current(state)
                st.session_state["state"] = state
                st.rerun()
            except Exception as e:
                st.error(f"{type(e).__name__}: {e}")

        tabs = st.tabs(["MRD", "PRD", "Roadmap", "Decision graph"])
        for tab, kind in zip(tabs[:3], ("mrd", "prd", "roadmap")):
            with tab:
                doc = state.memory.project.get(kind)
                if not doc:
                    st.info("Not generated yet — click the button above.")
                    continue
                st.markdown(_md(doc.get("markdown", "")))
                if doc.get("mermaid"):
                    render_mermaid(doc["mermaid"], height=380)
                    with st.expander("diagram source"):
                        st.code(doc["mermaid"], language="text")
        with tabs[3]:
            code = build_ledger_mermaid(state.ledger)
            render_mermaid(code, height=380)

        # ---------------- M5: baseline + evaluation ----------------
        if state.memory.project.get("mrd"):
            st.divider()
            st.subheader("🧪 Evaluation · multi-agent vs single-LLM baseline")
            st.caption("A one-pass baseline from the same idea, scored by an impartial judge on the four criteria.")
            if st.button("Generate baseline & score"):
                try:
                    with st.spinner("Generating baseline + scoring…"):
                        base = evaluation.generate_baseline(state.idea, client=build_client(s))
                        ma_text = "\n\n".join(
                            state.memory.project[k]["markdown"]
                            for k in ("mrd", "prd", "roadmap") if state.memory.project.get(k)
                        )
                        scores = evaluation.evaluate(state.idea, ma_text, base["markdown"], client=build_client(s))
                    st.session_state["baseline"] = base
                    st.session_state["eval"] = scores
                    st.rerun()
                except Exception as e:
                    st.error(f"{type(e).__name__}: {e}")

            ev = st.session_state.get("eval")
            if ev:
                crits = evaluation.CRITERIA
                ma, bl = ev.get("multi_agent", {}), ev.get("baseline", {})
                ma_row = [ma.get(c, 0) for c in crits]
                bl_row = [bl.get(c, 0) for c in crits]
                col_tbl, col_chart = st.columns([1, 1])
                with col_tbl:
                    st.dataframe(
                        {"criterion": crits + ["TOTAL"],
                         "Multi-agent": ma_row + [round(sum(ma_row), 1)],
                         "Baseline": bl_row + [round(sum(bl_row), 1)]},
                        use_container_width=True, hide_index=True,
                    )
                with col_chart:
                    st.bar_chart({"criterion": crits, "Multi-agent": ma_row, "Baseline": bl_row},
                                 x="criterion", y=["Multi-agent", "Baseline"], height=240)
                if ev.get("verdict"):
                    st.info("⚖️ " + ev["verdict"])
                with st.expander("Baseline documents (single-pass)"):
                    st.markdown(_md(st.session_state.get("baseline", {}).get("markdown", "")))


# ---------------- fill the top timeline placeholder with the latest DAG ----------------
with timeline_ph:
    _render_timeline_panel()
