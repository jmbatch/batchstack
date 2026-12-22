from pathlib import Path

from batchstack.results import parse_short_messages, parse_sipp_stats, percentile

FIX = Path(__file__).parent / "fixtures" / "sipp"   # real SIPp 3.7.9 output


def test_stats_pass():
    s = parse_sipp_stats(FIX / "pass_stats.csv")
    assert s["calls_total"] == 5 and s["calls_successful"] == 5 and s["calls_failed"] == 0
    assert s["failure_reasons"] == {} and s["retransmissions"] == 0


def test_stats_fail_reports_reasons():
    s = parse_sipp_stats(FIX / "fail_stats.csv")
    assert s["calls_failed"] == 2 and s["calls_successful"] == 0
    assert s["failure_reasons"] == {"MaxUDPRetrans": 2}
    assert s["retransmissions"] == 18


def test_stats_missing_file():
    assert parse_sipp_stats(FIX / "nope.csv") is None


def test_short_messages_uac_pass():
    m = parse_short_messages(FIX / "pass_shortmessages.csv")
    assert m["requests"]["sent"] == {"OPTIONS": 5}
    assert m["responses"]["received"] == {"200 OK": 5}
    assert m["unanswered_transactions"] == 0
    rt = m["response_time"]
    assert rt["count"] == 5
    assert 0 < rt["min_ms"] <= rt["p50_ms"] <= rt["p95_ms"] <= rt["max_ms"] < 100


def test_short_messages_uac_fail_counts_retransmits_once():
    m = parse_short_messages(FIX / "fail_shortmessages.csv")
    assert m["requests"]["sent"] == {"OPTIONS": 20}   # 2 calls x (1 + 9 retransmits)
    assert m["unanswered_transactions"] == 2
    assert m["response_time"] is None


def test_short_messages_uas_side():
    m = parse_short_messages(FIX / "uas_shortmessages.csv")
    assert m["requests"]["received"] == {"OPTIONS": 5}
    assert m["responses"]["sent"] == {"200 OK": 5}
    assert m["response_time"]["count"] == 5   # UAS processing time


def test_percentile_nearest_rank():
    vals = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    assert percentile(vals, 50) == 5.0
    assert percentile(vals, 95) == 10.0
    assert percentile([7.0], 95) == 7.0
