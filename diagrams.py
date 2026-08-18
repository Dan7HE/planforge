"""Mermaid rendering helpers (used by the M3.5 timeline and M4 documents).

render_mermaid embeds mermaid.js from a CDN and renders in an iframe (browser-side,
no extra pip). Callers should also offer a "graph source" fallback in case the CDN
is blocked. Node labels must be sanitized (no quotes / angle brackets) via _san.
"""
from __future__ import annotations

import re

import streamlit.components.v1 as components

MERMAID_JS = "https://cdn.jsdelivr.net/npm/mermaid@10/dist/mermaid.min.js"

KIND_EMOJI = {"debate": "🗣️", "converge": "⚖️", "hitl": "🙋", "start": "🎬", "branch": "🔀"}


def _san(text: str, maxlen: int = 40) -> str:
    """Make text safe to sit inside a Mermaid "..." node label."""
    t = (text or "").replace("\n", " ").replace('"', "'")
    for a, b in (("<", "("), (">", ")"), ("[", "("), ("]", ")"), ("{", "("), ("}", ")"), ("`", "'")):
        t = t.replace(a, b)
    t = t.strip()
    return (t[: maxlen - 1] + "…") if len(t) > maxlen else t


def _mermaid_doc(code: str) -> str:
    """HTML for a Mermaid diagram that renders ONLY once its container is visible.

    Streamlit renders inactive tabs as display:none (width 0). If Mermaid runs
    then, it can't measure text and produces negative-width SVG rects (broken
    gantt/flowchart). So we defer: initialize with startOnLoad=false and poll
    until the iframe body has real width, then run once.
    """
    return f"""<!DOCTYPE html><html><head>
<script src="{MERMAID_JS}"></script>
<script>
  mermaid.initialize({{startOnLoad:false, securityLevel:'loose', theme:'default', flowchart:{{useMaxWidth:true, htmlLabels:true}}, gantt:{{useMaxWidth:true}}}});
  var _rendered=false;
  function _tryRender(){{
    if(_rendered){{return;}}
    var el=document.querySelector('.mermaid');
    if(el && document.body.clientWidth>10){{
      _rendered=true;
      try{{ mermaid.run({{nodes:[el]}}); }}catch(e){{ console.log('mermaid', e); }}
    }} else {{ setTimeout(_tryRender, 250); }}
  }}
  window.addEventListener('load', _tryRender);
</script>
<style>body{{margin:0;background:transparent;font-family:-apple-system,BlinkMacSystemFont,sans-serif}}</style>
</head><body>
<div class="mermaid">
{code}
</div>
</body></html>"""


def render_mermaid(code: str, height: int = 420) -> None:
    components.html(_mermaid_doc(code), height=height, scrolling=True)


def build_timeline_mermaid(timeline) -> str:
    """A top-down DAG of the checkpoint tree, with the current node highlighted."""
    lines = ["graph TD"]
    for c in timeline.checkpoints:
        emoji = KIND_EMOJI.get(c.kind, "•")
        label = _san(f"{emoji} {c.id}: {c.label}", 40)
        lines.append(f'  {c.id}["{label}"]')
        if c.parent_id:
            lines.append(f"  {c.parent_id} --> {c.id}")
    if timeline.current_id:
        lines.append(
            f"  style {timeline.current_id} fill:#fff3cd,stroke:#fd7e14,stroke-width:3px"
        )
    return "\n".join(lines)


_STATUS_STYLE = {
    "Accepted": ("#d1e7dd", "#0f5132"),
    "Rejected": ("#f8d7da", "#842029"),
    "Revised": ("#fff3cd", "#664d03"),
}


def build_ledger_mermaid(ledger) -> str:
    """Deterministic decision-dependency graph, colored by status. No LLM needed."""
    lines = ["graph TD"]
    ids = {d.id for d in ledger.decisions}
    for d in ledger.decisions:
        lines.append(f'  {d.id}["{_san(f"{d.id}: {d.statement}", 46)}"]')
    for d in ledger.decisions:
        for dep in d.dependencies:
            m = re.search(r"D\d+", str(dep))
            if m and m.group(0) in ids and m.group(0) != d.id:
                lines.append(f"  {m.group(0)} --> {d.id}")
    for d in ledger.decisions:
        fill, stroke = _STATUS_STYLE.get(d.status, ("#e2e3e5", "#41464b"))
        lines.append(f"  style {d.id} fill:{fill},stroke:{stroke}")
    return "\n".join(lines)
