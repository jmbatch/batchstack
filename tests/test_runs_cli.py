import json
from unittest.mock import patch
from xml.etree import ElementTree as ET

import pytest
from typer.testing import CliRunner

from batchstack.main import app
from batchstack.networktools.sipp_docker import SIPpDockerExecutor
from batchstack.runner import MANIFEST_SCHEMA, RunConfig, TestRun, rebuild_report
from tests.test_runner import _fake_sipp_run

runner = CliRunner()


@pytest.fixture
def runs_dir(tmp_path):
    """Two real run directories made by TestRun (SIPp mocked with real trace fixtures)."""
    with patch("batchstack.runner.image_id", return_value="sha256:test"):
        for fixture, rc in (("fail", 1), ("pass", 0)):
            with patch.object(SIPpDockerExecutor, "run", _fake_sipp_run(fixture, rc)):
                TestRun(RunConfig(scenario="options", target="127.0.0.1:5070", capture=False,
                                  runs_dir=str(tmp_path))).execute()
    return tmp_path


def _dirs(runs_dir):
    return sorted(p.parent for p in runs_dir.glob("*/manifest.json"))


def _dir_with_status(runs_dir, status):
    # both fixture runs start in the same second, so name order doesn't say which is which
    return next(d for d in _dirs(runs_dir) if json.loads((d / "manifest.json").read_text())["status"] == status)


def test_run_writes_report_and_schema(runs_dir):
    d = _dir_with_status(runs_dir, "pass")
    m = json.loads((d / "manifest.json").read_text())
    assert m["schema"] == MANIFEST_SCHEMA == 2
    assert m["report"] == "report.html" and "report.html" in m["files"]
    assert (d / "report.html").read_text().startswith("<!DOCTYPE html>")
    assert m["analysis"] is None    # no capture, nothing to analyze


def test_runs_list(runs_dir):
    r = runner.invoke(app, ["runs", "list", "--runs-dir", str(runs_dir)], env={"COLUMNS": "200"})
    assert r.exit_code == 0, r.output
    assert "pass" in r.output and "fail" in r.output and "5/5" in r.output and "0/2" in r.output


def test_runs_show_by_prefix_and_latest(runs_dir):
    first = _dirs(runs_dir)[0].name
    r = runner.invoke(app, ["runs", "show", first[:20], "--runs-dir", str(runs_dir), "--json"])
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["run_id"] == first.split("_")[0]
    r = runner.invoke(app, ["runs", "show", "--runs-dir", str(runs_dir)])
    assert r.exit_code == 0 and "Run " in r.output


def test_runs_show_unknown(runs_dir):
    r = runner.invoke(app, ["runs", "show", "nope", "--runs-dir", str(runs_dir)])
    assert r.exit_code == 2 and "no run matching" in r.output


def test_runs_junit(runs_dir, tmp_path):
    out = tmp_path / "results.xml"
    r = runner.invoke(app, ["runs", "junit", "-o", str(out), "--runs-dir", str(runs_dir), "--fail-on-failure"])
    assert r.exit_code == 1
    suite = ET.parse(out).getroot()
    assert suite.get("tests") == "2" and suite.get("failures") == "1"


def test_rebuild_report_reanalyzes_capture(runs_dir):
    d = _dir_with_status(runs_dir, "pass")
    m = json.loads((d / "manifest.json").read_text())
    m["capture"] = {"file": "capture.pcapng", "iface": "any", "filter": "host x", "packets": 2}
    (d / "manifest.json").write_text(json.dumps(m))
    (d / "capture.pcapng").write_bytes(b"\x0a\x0d\x0d\x0a" + b"\0" * 28)
    fake = {"sip_messages": [{"frame": 1, "time": 0.0, "src": "a:1", "dst": "b:2", "is_request": True,
                              "label": "OPTIONS", "status_code": None, "call_id": "c", "cseq": "1 OPTIONS",
                              "resend": False, "has_sdp": False}],
            "rtp_streams": [], "errors": []}
    with patch("batchstack.runner.analyze_capture", return_value=fake):
        m2 = rebuild_report(d)
    assert m2["analysis"]["sip_messages"] == 1 and m2["analysis"]["calls_seen"] == 1
    assert "<svg" in (d / "report.html").read_text()


def test_run_cli_writes_junit(runs_dir, tmp_path):
    out = tmp_path / "one.xml"
    fake = json.loads((_dir_with_status(runs_dir, "pass") / "manifest.json").read_text())
    with patch("batchstack.cli.run.preflight", return_value=None), \
         patch("batchstack.runner.TestRun.execute", return_value=fake):
        r = runner.invoke(app, ["run", "options", "127.0.0.1", "--runs-dir", str(tmp_path), "--junit", str(out)])
    assert r.exit_code == 0, r.output
    assert ET.parse(out).getroot().get("tests") == "1"
