"""Parse SIPp trace output into plain dicts for summaries and manifests."""
import csv
import math
from collections import Counter
from pathlib import Path
from typing import Dict, List, Optional


def _int(v: str) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def parse_sipp_stats(path: Path) -> Optional[dict]:
    """
    Parse a SIPp -trace_stat CSV (';'-separated, one row per dump period) and return
    cumulative totals from the last row. None if the file is missing or empty.
    """
    if not path or not Path(path).is_file():
        return None
    with open(path, newline="") as f:
        rows = [r for r in csv.reader(f, delimiter=";") if any(r)]
    if len(rows) < 2:
        return None
    last = dict(zip(rows[0], rows[-1]))

    def c(name: str) -> int:  # cumulative counter
        return _int(last.get(f"{name}(C)"))

    failures = {
        k[len("Failed"):-len("(C)")]: _int(v)
        for k, v in last.items()
        if k.startswith("Failed") and k.endswith("(C)") and k != "FailedCall(C)" and _int(v)
    }
    return {
        "calls_total": c("OutgoingCall") + c("IncomingCall"),
        "calls_successful": c("SuccessfulCall"),
        "calls_failed": c("FailedCall"),
        "failure_reasons": failures,
        "retransmissions": c("Retransmissions"),
        "out_of_call_msgs": c("OutOfCallMsgs"),
        "dead_call_msgs": c("DeadCallMsgs"),
        "warnings": c("Warnings"),
        "fatal_errors": c("FatalErrors"),
        "elapsed": last.get("ElapsedTime(C)"),
    }


def percentile(sorted_vals: List[float], pct: float) -> float:
    """Nearest-rank percentile of an already sorted, non-empty list."""
    rank = max(1, math.ceil(pct / 100 * len(sorted_vals)))
    return sorted_vals[rank - 1]


def parse_short_messages(path: Path) -> Optional[dict]:
    """
    Parse a SIPp -trace_shortmsg file (tab-separated: date, time, epoch, S/R, Call-ID, CSeq,
    first line). Returns request/response counts by direction and per-transaction response
    times: first send of a request to the first final (>=200) response in the other direction.
    Using the first send means retransmission delay is included, as a caller would experience it.
    """
    if not path or not Path(path).is_file():
        return None

    requests: Dict[str, Counter] = {"sent": Counter(), "received": Counter()}
    responses: Dict[str, Counter] = {"sent": Counter(), "received": Counter()}
    pending: Dict[tuple, tuple] = {}   # (call_id, cseq) -> (epoch, direction) of first request
    rtts_ms: List[float] = []

    with open(path, newline="") as f:
        for row in csv.reader(f, delimiter="\t"):
            if len(row) < 7:
                continue
            _, _, epoch, direction, call_id, cseq, first_line = row[:7]
            try:
                ts = float(epoch)
            except ValueError:
                continue
            dkey = "sent" if direction == "S" else "received"
            key = (call_id, cseq)
            if first_line.startswith("SIP/2.0 "):
                status = first_line[len("SIP/2.0 "):].strip()
                responses[dkey][status] += 1
                code = _int(status.split(" ", 1)[0])
                req = pending.get(key)
                if code >= 200 and req and req[1] != direction:
                    rtts_ms.append((ts - req[0]) * 1000)
                    del pending[key]
            else:
                method = first_line.split(" ", 1)[0]
                requests[dkey][method] += 1
                if method != "ACK" and key not in pending:
                    pending[key] = (ts, direction)

    rt = None
    if rtts_ms:
        s = sorted(rtts_ms)
        rt = {
            "count": len(s),
            "min_ms": round(s[0], 3),
            "avg_ms": round(sum(s) / len(s), 3),
            "p50_ms": round(percentile(s, 50), 3),
            "p95_ms": round(percentile(s, 95), 3),
            "max_ms": round(s[-1], 3),
        }
    return {
        "requests": {d: dict(c) for d, c in requests.items()},
        "responses": {d: dict(c) for d, c in responses.items()},
        "unanswered_transactions": len(pending),
        "response_time": rt,
    }
