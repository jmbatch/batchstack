"""JUnit XML for runs, so CI systems (GitHub, GitLab, Jenkins) show pass/fail per scenario."""
from typing import Iterable
from xml.etree import ElementTree as ET


def _summary_lines(m: dict) -> list:
    sipp = m.get("sipp") or {}
    stats = sipp.get("stats") or {}
    rt = (sipp.get("messages") or {}).get("response_time") or {}
    lines = [f"run_dir: {m.get('run_dir', '')}", f"sipp exit: {sipp.get('exit_code')} ({sipp.get('exit_meaning')})"]
    if stats:
        lines.append(f"calls: {stats['calls_successful']}/{stats['calls_total']} successful, {stats['calls_failed']} failed")
        if stats["failure_reasons"]:
            lines.append("failure reasons: " + ", ".join(f"{k}={v}" for k, v in stats["failure_reasons"].items()))
    if rt:
        lines.append(f"response time ms: min {rt['min_ms']} avg {rt['avg_ms']} p95 {rt['p95_ms']} max {rt['max_ms']}")
    for s in (m.get("analysis") or {}).get("rtp_streams") or []:
        lines.append(f"rtp {s['src']} -> {s['dst']}: lost {s['lost_pct']}%, jitter max {s['jitter_ms']['max']} ms")
    lines += [f"warning: {w}" for w in m.get("warnings", [])]
    lines += [f"error: {e}" for e in m.get("errors", [])]
    return lines


def to_junit(manifests: Iterable[dict], suite_name: str = "batchstack") -> str:
    manifests = list(manifests)
    suite = ET.Element("testsuite", {
        "name": suite_name,
        "tests": str(len(manifests)),
        "failures": str(sum(m["status"] == "fail" for m in manifests)),
        "errors": str(sum(m["status"] == "error" for m in manifests)),
        "skipped": str(sum(m["status"] == "interrupted" for m in manifests)),
        "time": f"{sum(m.get('duration_s') or 0 for m in manifests):.3f}",
    })
    for m in manifests:
        cfg = m["config"]
        case = ET.SubElement(suite, "testcase", {
            "classname": f"batchstack.{cfg['scenario']}",
            "name": f"{cfg['scenario']} -> {cfg['target']}",
            "time": f"{m.get('duration_s') or 0:.3f}",
        })
        props = ET.SubElement(case, "properties")
        for k, v in (("run_id", m["run_id"]), ("run_dir", m.get("run_dir", "")), ("transport", cfg["transport"])):
            ET.SubElement(props, "property", {"name": k, "value": str(v)})
        lines = _summary_lines(m)
        if m["status"] == "fail":
            stats = (m.get("sipp") or {}).get("stats") or {}
            msg = (f"{stats.get('calls_failed')} of {stats.get('calls_total')} calls failed"
                   if stats else "run failed")
            ET.SubElement(case, "failure", {"message": msg, "type": "SIPpFailure"}).text = "\n".join(lines)
        elif m["status"] == "error":
            msg = (m.get("errors") or ["run error"])[0]
            ET.SubElement(case, "error", {"message": msg[:500], "type": "RunError"}).text = "\n".join(lines)
        elif m["status"] == "interrupted":
            ET.SubElement(case, "skipped", {"message": "interrupted"})
        ET.SubElement(case, "system-out").text = "\n".join(lines)
    ET.indent(suite)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(suite, encoding="unicode") + "\n"
