"""
Capture analysis: run tshark (from the capture image) over a run's pcapng and turn its output
into plain dicts: SIP messages for ladder diagrams, and RTP stream quality (loss, jitter).

tshark invocation lives in `tshark_*` functions; parsing is separate and pure so it can be
tested against saved tshark output.
"""
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

CAPTURE_IMAGE = "batchstack/capture:latest"

# One row per SIP message. Order matters: parse_sip_fields() unpacks in this order.
SIP_FIELDS = [
    "frame.number",
    "frame.time_epoch",
    "ip.src", "ipv6.src", "udp.srcport", "tcp.srcport",
    "ip.dst", "ipv6.dst", "udp.dstport", "tcp.dstport",
    "sip.Method", "sip.Status-Code", "sip.Status-Line",
    "sip.Call-ID", "sip.CSeq", "sip.resend",
    "sdp.media",
]


def _run_tshark(pcap: Path, args: List[str], timeout: int = 120) -> subprocess.CompletedProcess:
    """Run tshark in the capture image against a pcap on the host (mounted read-only)."""
    pcap = Path(pcap).resolve()
    return subprocess.run(
        ["docker", "run", "--rm", "-v", f"{pcap.parent}:/captures:ro", CAPTURE_IMAGE,
         "-r", f"/captures/{pcap.name}", *args],
        capture_output=True, text=True, timeout=timeout,
    )


def tshark_sip_fields(pcap: Path) -> str:
    args = ["-Y", "sip", "-T", "fields", "-E", "separator=/t", "-E", "occurrence=f"]
    for f in SIP_FIELDS:
        args += ["-e", f]
    p = _run_tshark(pcap, args)
    if p.returncode != 0:
        raise RuntimeError(f"tshark failed: {p.stderr.strip()}")
    return p.stdout


def tshark_rtp_streams(pcap: Path) -> str:
    # Heuristic RTP detection finds streams even when the SDP that set them up wasn't captured.
    p = _run_tshark(pcap, ["-q", "--enable-heuristic", "rtp_udp", "-z", "rtp,streams"])
    if p.returncode != 0:
        raise RuntimeError(f"tshark failed: {p.stderr.strip()}")
    return p.stdout


def _endpoint(ip4: str, ip6: str, udp: str, tcp: str) -> str:
    ip = ip4 or ip6
    port = udp or tcp
    if ip6 and not ip4:
        ip = f"[{ip}]"
    return f"{ip}:{port}" if port else ip


def parse_sip_fields(text: str) -> List[dict]:
    """Parse `tshark -T fields` output for SIP_FIELDS into message dicts, in capture order."""
    msgs = []
    for line in text.splitlines():
        if not line.strip():
            continue
        cols = line.split("\t")
        cols += [""] * (len(SIP_FIELDS) - len(cols))
        (frame, epoch, s4, s6, sudp, stcp, d4, d6, dudp, dtcp,
         method, code, status_line, call_id, cseq, resend, media) = cols[:len(SIP_FIELDS)]
        try:
            t = float(epoch)
        except ValueError:
            continue
        if method:
            label = method
        else:
            # Status-Line is "SIP/2.0 200 OK"; keep "200 OK"
            label = status_line.split(" ", 1)[1] if status_line.startswith("SIP/2.0 ") else code
        msgs.append({
            "frame": int(frame) if frame.isdigit() else None,
            "time": t,
            "src": _endpoint(s4, s6, sudp, stcp),
            "dst": _endpoint(d4, d6, dudp, dtcp),
            "is_request": bool(method),
            "label": label,
            "status_code": int(code) if code.isdigit() else None,
            "call_id": call_id,
            "cseq": cseq,
            "resend": resend.lower() in ("1", "true"),
            "has_sdp": bool(media),
        })
    return msgs


def group_calls(msgs: List[dict]) -> Dict[str, List[dict]]:
    """Messages grouped by Call-ID, preserving first-seen order of calls."""
    calls: Dict[str, List[dict]] = {}
    for m in msgs:
        calls.setdefault(m["call_id"] or "(no Call-ID)", []).append(m)
    return calls


def _num(s: str) -> Optional[float]:
    try:
        return float(s.rstrip("%"))
    except ValueError:
        return None


def parse_rtp_streams(text: str) -> List[dict]:
    """
    Parse `tshark -q -z rtp,streams`. Data rows (tshark 4.x) look like:

      1.000000  5.980000  10.1.0.10 40000  10.1.0.20 50000 0x1234ABCD  g711U  247  3 (1.2%)
          12.563  20.244  80.000  0.000  0.553  2.848 X

    i.e. start, end, src, sport, dst, dport, SSRC, payload, packets, lost (lost%), min/mean/max
    delta (ms), min/mean/max jitter (ms), and "X" when tshark flags a problem. Columns are found
    relative to the SSRC and the "(x%)" token, because payload names can contain spaces and
    lost can be negative (duplicates).
    """
    streams = []
    for line in text.splitlines():
        parts = line.split()
        try:
            i = next(n for n, p in enumerate(parts) if p.lower().startswith("0x") and n >= 4)
            pct = next(n for n, p in enumerate(parts) if n > i and p.startswith("(") and p.endswith("%)"))
        except StopIteration:
            continue
        rest = parts[pct + 1:]
        if pct - i < 4 or len(rest) < 6:
            continue
        nums = [_num(x) for x in rest[:6]]
        packets, lost = parts[pct - 2], parts[pct - 1]
        streams.append({
            "start_s": _num(parts[i - 6]) if i >= 6 else None,
            "end_s": _num(parts[i - 5]) if i >= 6 else None,
            "src": f"{parts[i - 4]}:{parts[i - 3]}",
            "dst": f"{parts[i - 2]}:{parts[i - 1]}",
            "ssrc": parts[i],
            "payload": " ".join(parts[i + 1:pct - 2]),
            "packets": int(packets) if packets.lstrip("-").isdigit() else None,
            "lost": int(lost) if lost.lstrip("-").isdigit() else None,
            "lost_pct": _num(parts[pct].strip("()")),
            "delta_ms": {"min": nums[0], "mean": nums[1], "max": nums[2]},
            "jitter_ms": {"min": nums[3], "mean": nums[4], "max": nums[5]},
            "problem": len(rest) > 6 and rest[6] == "X",
        })
    return streams


def analyze_capture(pcap: Path) -> dict:
    """Run every analysis over a capture. Failures are reported per section, not raised."""
    out: dict = {"sip_messages": None, "rtp_streams": None, "errors": []}
    try:
        out["sip_messages"] = parse_sip_fields(tshark_sip_fields(pcap))
    except (RuntimeError, subprocess.SubprocessError) as e:
        out["errors"].append(f"SIP extraction: {e}")
    try:
        out["rtp_streams"] = parse_rtp_streams(tshark_rtp_streams(pcap))
    except (RuntimeError, subprocess.SubprocessError) as e:
        out["errors"].append(f"RTP analysis: {e}")
    return out
