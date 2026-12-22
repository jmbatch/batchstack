"""
Single-file HTML report for a run: summary, response codes, timing, RTP quality and SIP ladder
diagrams (inline SVG, no external scripts, so it opens offline straight from the run folder).
"""
from datetime import datetime
from html import escape
from typing import Dict, List, Optional

from batchstack.analysis import group_calls

MAX_LADDERS = 25          # calls drawn; failed calls are drawn first
MAX_LADDER_ROWS = 200     # messages per ladder
COL_W = 210
ROW_H = 30
TOP = 56
LEFT = 70                 # room for the time column


def _e(v) -> str:
    return escape(str(v)) if v is not None else "–"


def _when(iso: str) -> str:
    """Manifest times are UTC ISO-8601; show them readably, still in UTC (the report may be read anywhere)."""
    try:
        return datetime.fromisoformat(iso).strftime("%Y-%m-%d %H:%M:%S UTC")
    except (TypeError, ValueError):
        return _e(iso)


def call_failed(msgs: List[dict]) -> bool:
    """A call failed if any final response was >= 400, or the first request never got a final response."""
    finals = [m for m in msgs if not m["is_request"] and (m["status_code"] or 0) >= 200]
    if any(m["status_code"] >= 400 for m in finals):
        return True
    return not finals


def ladder_svg(msgs: List[dict]) -> str:
    """Sequence diagram of one call: a column per endpoint, an arrow per message."""
    rows = msgs[:MAX_LADDER_ROWS]
    parts: List[str] = []
    for m in rows:
        for ep in (m["src"], m["dst"]):
            if ep not in parts:
                parts.append(ep)
    col = {ep: LEFT + COL_W // 2 + i * COL_W for i, ep in enumerate(parts)}
    width = LEFT + COL_W * max(len(parts), 2)
    height = TOP + ROW_H * len(rows) + 24
    t0 = rows[0]["time"] if rows else 0.0

    out = [
        f'<svg class="ladder" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="SIP ladder diagram">'
    ]
    for ep, x in col.items():
        out.append(f'<text class="ep" x="{x}" y="22" text-anchor="middle">{_e(ep)}</text>')
        out.append(f'<line class="life" x1="{x}" y1="32" x2="{x}" y2="{height - 8}"/>')
    for i, m in enumerate(rows):
        y = TOP + i * ROW_H
        x1, x2 = col[m["src"]], col[m["dst"]]
        kind = "req" if m["is_request"] else ("err" if (m["status_code"] or 0) >= 400 else "rsp")
        if m["resend"]:
            kind += " resend"
        label = m["label"] + (" (SDP)" if m["has_sdp"] else "") + (" ↻" if m["resend"] else "")
        direction = 1 if x2 >= x1 else -1
        tip = x2 - direction * 2
        out.append(f'<text class="t" x="8" y="{y + 4}">{(m["time"] - t0) * 1000:.1f} ms</text>')
        out.append(f'<g class="msg {kind}"><title>frame {_e(m["frame"])} · CSeq {_e(m["cseq"])}</title>')
        out.append(f'<line x1="{x1}" y1="{y}" x2="{tip}" y2="{y}"/>')
        out.append(
            f'<path d="M{tip},{y} l{-direction * 8},-4 l0,8 z"/>'
        )
        out.append(f'<text x="{(x1 + x2) / 2}" y="{y - 6}" text-anchor="middle">{_e(label)}</text></g>')
    if len(msgs) > MAX_LADDER_ROWS:
        out.append(
            f'<text class="t" x="8" y="{height - 6}">… {len(msgs) - MAX_LADDER_ROWS} more messages not shown</text>'
        )
    out.append("</svg>")
    return "".join(out)


def _kv_table(rows: List[tuple]) -> str:
    body = "".join(f"<tr><th>{_e(k)}</th><td>{v}</td></tr>" for k, v in rows)
    return f'<table class="kv">{body}</table>'


def _counts_table(title: str, counts: Optional[Dict[str, int]]) -> str:
    if not counts:
        return ""
    body = "".join(
        f'<tr><td>{_e(k)}</td><td class="num">{v}</td></tr>' for k, v in sorted(counts.items())
    )
    return f'<table class="grid"><thead><tr><th>{_e(title)}</th><th class="num">Count</th></tr></thead><tbody>{body}</tbody></table>'


def _tile(label: str, value: str, tone: str = "") -> str:
    return f'<div class="tile {tone}"><div class="v">{value}</div><div class="l">{_e(label)}</div></div>'


def _rtp_table(streams: List[dict]) -> str:
    if not streams:
        return '<p class="muted">No RTP streams in the capture.</p>'
    head = ("Source", "Destination", "SSRC", "Payload", "Packets", "Lost", "Loss %",
            "Jitter mean", "Jitter max", "Max delta")
    rows = []
    for s in streams:
        bad = s["problem"] or (s["lost_pct"] or 0) > 1 or (s["jitter_ms"]["max"] or 0) > 30
        rows.append(
            f'<tr class="{"bad" if bad else ""}"><td>{_e(s["src"])}</td><td>{_e(s["dst"])}</td>'
            f'<td><code>{_e(s["ssrc"])}</code></td><td>{_e(s["payload"])}</td>'
            f'<td class="num">{_e(s["packets"])}</td><td class="num">{_e(s["lost"])}</td>'
            f'<td class="num">{_e(s["lost_pct"])}</td>'
            f'<td class="num">{_e(s["jitter_ms"]["mean"])} ms</td><td class="num">{_e(s["jitter_ms"]["max"])} ms</td>'
            f'<td class="num">{_e(s["delta_ms"]["max"])} ms</td></tr>'
        )
    th = "".join(f'<th class="{"num" if i >= 4 else ""}">{h}</th>' for i, h in enumerate(head))
    return f'<div class="scroll"><table class="grid"><thead><tr>{th}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def _ladders(sip_messages: Optional[List[dict]]) -> str:
    if sip_messages is None:
        return '<p class="muted">No capture analysis available.</p>'
    if not sip_messages:
        return '<p class="muted">No SIP messages in the capture.</p>'
    calls = group_calls(sip_messages)
    ordered = sorted(calls.items(), key=lambda kv: not call_failed(kv[1]))  # failed first, stable
    shown = ordered[:MAX_LADDERS]
    out = []
    for i, (cid, msgs) in enumerate(shown):
        failed = call_failed(msgs)
        badge = '<span class="badge fail">failed</span>' if failed else '<span class="badge pass">ok</span>'
        open_attr = " open" if i < 3 or failed else ""
        out.append(
            f'<details class="call"{open_attr}><summary>{badge} <code>{_e(cid)}</code> '
            f'<span class="muted">· {len(msgs)} messages</span></summary>'
            f'<div class="scroll">{ladder_svg(msgs)}</div></details>'
        )
    if len(calls) > MAX_LADDERS:
        out.append(f'<p class="muted">{len(calls) - MAX_LADDERS} more calls not drawn (failed calls are drawn first).</p>')
    return "".join(out)


CSS = """
:root{--bg:#f7f7f5;--panel:#fff;--ink:#1d1d1b;--muted:#6b6b66;--line:#dcdcd6;--accent:#2f5bd3;
--ok:#1f7a4d;--ok-bg:#e3f3ea;--bad:#b42318;--bad-bg:#fdecea;--warn:#8a5a00;--warn-bg:#fff4dc;
--req:#2f5bd3;--rsp:#1f7a4d;--err:#b42318;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#141414;--panel:#1d1d1d;--ink:#ececea;
--muted:#9a9a94;--line:#333;--accent:#7b9cff;--ok:#5fd39a;--ok-bg:#163326;--bad:#ff8a80;--bad-bg:#3a1a17;
--warn:#f5c560;--warn-bg:#3a2e12;--req:#7b9cff;--rsp:#5fd39a;--err:#ff8a80}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:16px;margin:32px 0 12px}
a{color:var(--accent)}a:visited{color:var(--accent)}.muted{color:var(--muted)}code{font-family:var(--mono);font-size:12.5px}
.head{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}
.badge{display:inline-block;padding:2px 10px;border-radius:999px;font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.04em}
.badge.pass{background:var(--ok-bg);color:var(--ok)}.badge.fail,.badge.error{background:var(--bad-bg);color:var(--bad)}
.badge.interrupted{background:var(--warn-bg);color:var(--warn)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:20px}
.tile{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px}
.tile .v{font-size:22px;font-weight:650;font-variant-numeric:tabular-nums}.tile .l{color:var(--muted);font-size:12px}
.tile.bad .v{color:var(--bad)}.tile.ok .v{color:var(--ok)}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:16px}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:6px 10px;border-bottom:1px solid var(--line);vertical-align:top}
.kv th{width:1%;white-space:nowrap;padding-right:18px;color:var(--muted);font-weight:500}.kv td{overflow-wrap:anywhere}.grid thead th{color:var(--muted);font-weight:500;font-size:12px}
.num{text-align:right;font-variant-numeric:tabular-nums}tr.bad td{color:var(--bad)}
.scroll{overflow-x:auto}.notice{padding:10px 14px;border-radius:8px;margin-top:12px}
.notice.warn{background:var(--warn-bg);color:var(--warn)}.notice.err{background:var(--bad-bg);color:var(--bad)}
details.call{background:var(--panel);border:1px solid var(--line);border-radius:10px;margin-bottom:10px}
details.call summary{cursor:pointer;padding:10px 14px}details.call .scroll{padding:0 8px 8px}
.ladder text{font-family:var(--mono);font-size:12px;fill:var(--ink)}.ladder .ep{font-weight:600}
.ladder .t{fill:var(--muted);font-size:11px}.ladder .life{stroke:var(--line);stroke-width:1.5}
.ladder .msg line{stroke-width:1.6}.ladder .req line{stroke:var(--req)}.ladder .req path{fill:var(--req)}
.ladder .rsp line{stroke:var(--rsp)}.ladder .rsp path{fill:var(--rsp)}
.ladder .err line{stroke:var(--err)}.ladder .err path{fill:var(--err)}.ladder .err text{fill:var(--err)}
.ladder .resend line{stroke-dasharray:5 4}
ul.files{columns:2;padding-left:18px}@media(max-width:600px){ul.files{columns:1}}
pre{background:var(--bg);padding:10px;border-radius:6px;overflow-x:auto;font-size:12px;white-space:pre-wrap;word-break:break-all}
"""


def build_report(manifest: dict, sip_messages: Optional[List[dict]]) -> str:
    m = manifest
    cfg = m["config"]
    sipp = m.get("sipp") or {}
    stats = sipp.get("stats") or {}
    msgs = sipp.get("messages") or {}
    rt = msgs.get("response_time") or {}
    cap = m.get("capture") or {}
    analysis = m.get("analysis") or {}
    status = m["status"]

    tiles = [
        _tile("Calls successful", f'{stats.get("calls_successful", "–")}/{stats.get("calls_total", "–")}',
              "ok" if stats and not stats.get("calls_failed") else ""),
        _tile("Calls failed", str(stats.get("calls_failed", "–")), "bad" if stats.get("calls_failed") else ""),
        _tile("Response time p95", f'{rt["p95_ms"]:.1f} ms' if rt else "–"),
        _tile("Retransmissions", str(stats.get("retransmissions", "–")),
              "bad" if stats.get("retransmissions") else ""),
        _tile("Packets captured", str(cap.get("packets", "–"))),
    ]
    rtp = analysis.get("rtp_streams")
    if rtp:
        worst = max((s["lost_pct"] or 0) for s in rtp)
        tiles.append(_tile("Worst RTP loss", f"{worst:.1f}%", "bad" if worst > 1 else "ok"))

    notices = "".join(f'<div class="notice warn">{_e(w)}</div>' for w in m.get("warnings", []))
    notices += "".join(f'<div class="notice err">{_e(e)}</div>' for e in m.get("errors", []))
    notices += "".join(f'<div class="notice warn">{_e(e)}</div>' for e in analysis.get("errors", []))

    run_rows = [
        ("Scenario", f'<a href="{_e(m["scenario"]["copy"])}">{_e(m["scenario"]["copy"])}</a> '
                     f'<span class="muted">from {_e(m["scenario"]["source"])}</span>'),
        ("Target", f'{_e(cfg["target"])} <span class="muted">· {_e(cfg["transport"])} · network {_e(cfg["network"])}</span>'),
        ("Calls / rate", f'{_e(cfg["count"])} @ {_e(cfg["rate"])}/s'),
        ("Started", _when(m["started_at"])),
        ("Duration", f'{_e(m["duration_s"])} s'),
        ("SIPp exit", f'{_e(sipp.get("exit_code"))} <span class="muted">{_e(sipp.get("exit_meaning"))}</span>'),
        ("Capture", f'<a href="{_e(cap["file"])}">{_e(cap["file"])}</a> <span class="muted">· filter {_e(cap.get("filter"))}</span>'
         if cap else "not recorded"),
    ]
    timing_rows = [(k, f'{rt[f"{k}_ms"]:.3f} ms') for k in ("min", "avg", "p50", "p95", "max")] if rt else []

    files = "".join(f'<li><a href="{_e(f)}"><code>{_e(f)}</code></a></li>' for f in m.get("files", []))
    commands = "".join(
        f'<p class="muted">{_e(name)}</p><pre>{_e(" ".join(cmd))}</pre>' for name, cmd in m.get("commands", {}).items()
    )

    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Run {_e(m["run_id"])}</title><style>{CSS}</style></head>
<body><main>
<div class="head"><div><h1>{_e(cfg["scenario"])} → {_e(cfg["target"])}</h1>
<div class="muted">Run {_e(m["run_id"])} · batchstack {_e(m.get("batchstack_version"))} · {_e(m.get("host"))}</div></div>
<span class="badge {_e(status)}">{_e(status)}</span></div>
{notices}
<div class="tiles">{"".join(tiles)}</div>

<h2>Run</h2>
<div class="cols"><div class="panel">{_kv_table(run_rows)}</div>
<div class="panel">{_kv_table(timing_rows) if timing_rows else '<p class="muted">No response times recorded.</p>'}</div></div>

<h2>Messages</h2>
<div class="cols">
<div class="panel">{_counts_table("Responses received", (msgs.get("responses") or {}).get("received")) or '<p class="muted">None received.</p>'}</div>
<div class="panel">{_counts_table("Failure reason", stats.get("failure_reasons")) or '<p class="muted">No failures.</p>'}</div>
</div>

<h2>RTP quality</h2>
<div class="panel">{_rtp_table(rtp or [])}</div>

<h2>Call flows</h2>
{_ladders(sip_messages)}

<h2>Files</h2>
<div class="panel"><ul class="files">{files}</ul></div>

<h2>Commands</h2>
<details class="panel"><summary>Exact docker commands</summary>{commands}</details>
</main></body></html>
"""
