from html.parser import HTMLParser
from xml.etree import ElementTree as ET

from batchstack.junit import to_junit
from batchstack.report import MAX_LADDERS, build_report, call_failed, ladder_svg

A, B = "10.1.0.10:5061", "10.1.0.20:5060"


def msg(t, src, dst, label, call="c1", code=None, req=None, resend=False, sdp=False, frame=1):
    is_req = req if req is not None else code is None
    return {"frame": frame, "time": t, "src": src, "dst": dst, "is_request": is_req, "label": label,
            "status_code": code, "call_id": call, "cseq": "1 INVITE", "resend": resend, "has_sdp": sdp}


def ok_call(call="c1"):
    return [msg(0.0, A, B, "INVITE", call, sdp=True), msg(0.01, B, A, "100 Trying", call, 100),
            msg(0.05, B, A, "200 OK", call, 200, sdp=True), msg(0.06, A, B, "ACK", call)]


def failed_call(call="bad"):
    return [msg(0.0, A, B, "INVITE", call), msg(0.5, A, B, "INVITE", call, resend=True),
            msg(0.7, B, A, "486 Busy Here", call, 486)]


def manifest(status="pass", **over):
    m = {
        "run_id": "20261221-120000-abcd", "status": status, "started_at": "2026-12-21T17:00:00+00:00",
        "duration_s": 3.2, "batchstack_version": "0.2.0", "host": "box",
        "config": {"scenario": "options", "target": "10.1.0.20:5060", "transport": "u1", "network": "host",
                   "count": 2, "rate": 1},
        "scenario": {"source": "/x/options.xml", "copy": "scenario.xml", "sha256": "0" * 64},
        "sipp": {"exit_code": 0, "exit_meaning": "all calls successful",
                 "stats": {"calls_total": 2, "calls_successful": 2, "calls_failed": 0, "failure_reasons": {},
                           "retransmissions": 0},
                 "messages": {"requests": {"sent": {"OPTIONS": 2}, "received": {}},
                              "responses": {"sent": {}, "received": {"200 OK": 2}},
                              "unanswered_transactions": 0,
                              "response_time": {"count": 2, "min_ms": 1.0, "avg_ms": 1.5, "p50_ms": 1.0,
                                                "p95_ms": 2.0, "max_ms": 2.0}}},
        "capture": {"file": "capture.pcapng", "iface": "any", "filter": "host 10.1.0.20", "packets": 4},
        "analysis": {"sip_messages": 4, "calls_seen": 2, "rtp_streams": [], "errors": []},
        "commands": {"sipp": ["docker", "run", "x"]}, "warnings": [], "errors": [],
        "files": ["capture.pcapng", "manifest.json", "report.html"], "report": "report.html",
        "run_dir": "/runs/x",
    }
    m.update(over)
    return m


class _Collector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.scripts = [], 0

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.scripts += tag == "script"


def test_call_failed():
    assert not call_failed(ok_call())
    assert call_failed(failed_call())
    assert call_failed([msg(0, A, B, "INVITE")])          # never answered


def test_ladder_svg_draws_endpoints_and_messages():
    svg = ladder_svg(ok_call())
    assert svg.startswith("<svg") and svg.endswith("</svg>")
    assert A in svg and B in svg
    assert "INVITE (SDP)" in svg and "200 OK (SDP)" in svg and "ACK" in svg
    assert svg.count('class="msg ') == 4


def test_ladder_marks_retransmissions_and_errors():
    svg = ladder_svg(failed_call())
    assert 'class="msg req resend"' in svg and "↻" in svg
    assert 'class="msg err"' in svg


def test_report_is_self_contained_and_escaped():
    evil = "<script>alert(1)</script>"
    html = build_report(manifest(config={**manifest()["config"], "target": evil}),
                        ok_call() + [msg(0, A, B, "OPTIONS", call=evil)])
    p = _Collector()
    p.feed(html)
    assert p.scripts == 0                      # no scripts at all, injected or otherwise
    assert evil not in html and "&lt;script&gt;" in html
    assert "<svg" in html and 'class="badge pass"' in html


def test_report_draws_failed_calls_first_and_caps_ladders():
    calls = []
    for i in range(MAX_LADDERS + 5):
        calls += ok_call(f"ok-{i}")
    calls += failed_call("the-failed-one")
    html = build_report(manifest(), calls)
    assert html.count("<details class=\"call\"") == MAX_LADDERS
    assert html.index("the-failed-one") < html.index("ok-0")
    assert "6 more calls not drawn" in html


def test_report_without_capture_analysis():
    html = build_report(manifest(capture=None, analysis=None), None)
    assert "No capture analysis available" in html and "not recorded" in html


def test_report_flags_bad_rtp():
    stream = {"src": "10.1.0.10:40000", "dst": "10.1.0.20:50000", "ssrc": "0x1", "payload": "g711U",
              "packets": 247, "lost": 3, "lost_pct": 1.2, "delta_ms": {"min": 20, "mean": 20, "max": 30},
              "jitter_ms": {"min": 0, "mean": 1.0, "max": 3.0}, "problem": False}
    html = build_report(manifest(analysis={"rtp_streams": [stream], "errors": []}), ok_call())
    assert '<tr class="bad">' in html and "Worst RTP loss" in html


def test_junit_counts_and_messages():
    failing = manifest("fail", run_id="r2")
    failing["sipp"]["stats"] = {**failing["sipp"]["stats"], "calls_failed": 1, "calls_successful": 1,
                                "failure_reasons": {"MaxUDPRetrans": 1}}
    xml = to_junit([manifest(), failing, manifest("error", errors=["capture exited"]),
                    manifest("interrupted")])
    suite = ET.fromstring(xml)
    assert (suite.get("tests"), suite.get("failures"), suite.get("errors"), suite.get("skipped")) == ("4", "1", "1", "1")
    cases = suite.findall("testcase")
    assert cases[1].find("failure").get("message") == "1 of 2 calls failed"
    assert "MaxUDPRetrans=1" in cases[1].find("failure").text
    assert cases[2].find("error").get("message") == "capture exited"
    assert cases[0].find("failure") is None
    props = {p.get("name"): p.get("value") for p in cases[0].iter("property")}
    assert props["run_id"] == "20261221-120000-abcd"
