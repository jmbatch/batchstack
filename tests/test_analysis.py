"""Parsers checked against real tshark 4.x output for tests/pcapgen.py's known pcap."""
from pathlib import Path

import pytest

from batchstack.analysis import group_calls, parse_rtp_streams, parse_sip_fields
from batchstack.report import build_report, call_failed
from tests.test_report import manifest

FIX = Path(__file__).parent / "fixtures" / "tshark"


def sip_msgs():
    return parse_sip_fields((FIX / "sip_fields.tsv").read_text())


def rtp_streams():
    return {s["ssrc"]: s for s in parse_rtp_streams((FIX / "rtp_streams.txt").read_text())}


def test_sip_messages_in_capture_order():
    msgs = sip_msgs()
    assert [m["label"] for m in msgs] == [
        "OPTIONS", "200 OK", "INVITE", "INVITE", "100 Trying", "486 Busy Here", "ACK"]
    first = msgs[0]
    assert (first["src"], first["dst"], first["is_request"]) == ("10.1.0.10:5061", "10.1.0.20:5060", True)
    assert msgs[1]["status_code"] == 200 and not msgs[1]["is_request"]
    assert msgs[1]["time"] - first["time"] == pytest.approx(0.0125, abs=1e-6)


def test_sip_retransmission_and_sdp_detected():
    invites = [m for m in sip_msgs() if m["label"] == "INVITE"]
    assert [m["resend"] for m in invites] == [False, True]
    assert all(m["has_sdp"] for m in invites)


def test_calls_grouped_and_outcomes():
    calls = group_calls(sip_msgs())
    assert list(calls) == ["call-1@test", "call-2@test"]
    assert not call_failed(calls["call-1@test"])
    assert call_failed(calls["call-2@test"])       # 486


def test_rtp_streams_match_known_loss():
    streams = rtp_streams()
    lossy, clean = streams["0x1234ABCD"], streams["0x99887766"]
    assert (lossy["src"], lossy["dst"], lossy["payload"]) == ("10.1.0.10:40000", "10.1.0.20:50000", "g711U")
    assert (lossy["packets"], lossy["lost"], lossy["lost_pct"]) == (247, 3, 1.2)
    assert lossy["problem"] and lossy["delta_ms"]["max"] == 80.0      # the 3-packet gap
    assert 0 < lossy["jitter_ms"]["max"] < 10
    assert (clean["packets"], clean["lost"], clean["problem"]) == (250, 0, False)
    assert clean["jitter_ms"]["max"] == 0.0


def test_rtp_parser_ignores_headers_and_handles_negative_loss():
    text = (FIX / "rtp_streams.txt").read_text().replace("   0 (0.0%)", "  -1 (-0.4%)")
    clean = {s["ssrc"]: s for s in parse_rtp_streams(text)}["0x99887766"]
    assert clean["lost"] == -1 and clean["lost_pct"] == -0.4
    assert parse_rtp_streams("========\n   Start time  End time  Src IP addr  Port\n") == []


def test_report_from_real_analysis():
    m = manifest("fail", analysis={"rtp_streams": list(rtp_streams().values()), "errors": []})
    html = build_report(m, sip_msgs())
    assert html.count('<tr class="bad">') == 1        # only the lossy stream
    assert "486 Busy Here" in html and "INVITE (SDP) ↻" in html
    assert html.index("call-2@test") < html.index("call-1@test")   # failed call drawn first
