import json
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from batchstack.main import app
from batchstack.networktools.sipp_docker import SIPpDockerExecutor
from batchstack.runner import RunConfig, TestRun, default_capture_filter, split_target

FIX = Path(__file__).parent / "fixtures" / "sipp"


@pytest.mark.parametrize("target,expected", [
    ("10.0.0.1", ("10.0.0.1", None)),
    ("10.0.0.1:5080", ("10.0.0.1", 5080)),
    ("pbx.example:5060", ("pbx.example", 5060)),
    ("[2001:db8::1]:5062", ("2001:db8::1", 5062)),
    ("2001:db8::1", ("2001:db8::1", None)),
])
def test_split_target(target, expected):
    assert split_target(target) == expected


def test_default_filter_resolves_ip():
    assert default_capture_filter("127.0.0.1:5070") == ("host 127.0.0.1", None)


def test_default_filter_falls_back_to_port():
    import socket
    with patch("batchstack.runner.socket.getaddrinfo", side_effect=socket.gaierror):
        bpf, warn = default_capture_filter("no-such-host.invalid:5080")
    assert bpf == "port 5080" and "no RTP" in warn


def _fake_sipp_run(fixture: str, rc: int):
    """Stand-in for SIPpDockerExecutor.run that drops real SIPp output where SIPp would."""
    def run(self, console_log=None):
        prefix = self.trace_dir_host / self.trace_prefix
        shutil.copy(FIX / f"{fixture}_stats.csv", f"{prefix}_stats.csv")
        shutil.copy(FIX / f"{fixture}_shortmessages.csv", f"{prefix}_shortmessages.csv")
        if console_log:
            Path(console_log).write_text("sipp screen\n")
        self.returncode = rc
        return rc == 0
    return run


@pytest.fixture
def no_docker():
    with patch("batchstack.runner.image_id", return_value="sha256:test"):
        yield


@pytest.mark.parametrize("fixture,rc,status", [("pass", 0, "pass"), ("fail", 1, "fail")])
def test_run_without_capture_writes_manifest(fixture, rc, status, tmp_path, no_docker):
    with patch.object(SIPpDockerExecutor, "run", _fake_sipp_run(fixture, rc)):
        tr = TestRun(RunConfig(scenario="options", target="127.0.0.1:5070", capture=False, runs_dir=str(tmp_path)))
        m = tr.execute()

    assert m["status"] == status
    assert tr.run_dir.name.endswith("_options")
    on_disk = json.loads((tr.run_dir / "manifest.json").read_text())
    assert on_disk == m
    assert (tr.run_dir / "scenario.xml").read_bytes() == tr.scenario_path.read_bytes()
    assert len(m["scenario"]["sha256"]) == 64
    assert m["images"] == {"sipp": "sha256:test", "capture": None}
    assert m["commands"]["sipp"][:2] == ["docker", "run"] and "capture" not in m["commands"]
    assert m["sipp"]["exit_code"] == rc
    assert m["sipp"]["stats"]["calls_total"] in (5, 2)
    assert "sipp/console.log" in m["files"] and "manifest.json" in m["files"]


def test_unknown_scenario_rejected(tmp_path):
    with pytest.raises(FileNotFoundError):
        TestRun(RunConfig(scenario="nope", target="127.0.0.1", runs_dir=str(tmp_path)))


@pytest.mark.parametrize("status,code", [("pass", 0), ("fail", 1), ("error", 2), ("interrupted", 130)])
def test_cli_exit_codes(status, code, tmp_path):
    fake = {
        "status": status, "run_id": "x", "duration_s": 1.0, "warnings": [], "errors": [],
        "scenario": {"copy": "scenario.xml", "source": "options.xml"},
        "config": {"target": "t", "transport": "u1", "network": "host"},
        "sipp": None, "capture": None,
    }
    with patch("batchstack.cli.run.preflight", return_value=None), \
         patch("batchstack.runner.TestRun.execute", return_value=fake):
        r = CliRunner().invoke(app, ["run", "options", "127.0.0.1", "--runs-dir", str(tmp_path), "--json"])
    assert r.exit_code == code, r.output
    assert json.loads(r.output)["status"] == status


def _manifest_with(tr, packets, msgs_fixture):
    from batchstack.results import parse_short_messages
    tr.manifest = {
        "capture": {"packets": packets},
        "sipp": {"messages": parse_short_messages(FIX / f"{msgs_fixture}_shortmessages.csv")},
        "warnings": [],
    }


@pytest.mark.parametrize("packets,warns", [(1, True), (10, False), (14, False)])
def test_capture_completeness_check(packets, warns, tmp_path):
    # regression: a real run captured 1 packet for an OPTIONS + 200 OK exchange
    tr = TestRun(RunConfig(scenario="options", target="127.0.0.1", runs_dir=str(tmp_path)))
    _manifest_with(tr, packets, "pass")   # pass fixture = 10 SIP messages
    tr._check_capture_complete()
    assert bool(tr.manifest["warnings"]) is warns


def test_capture_drains_after_sipp_before_stop(tmp_path, no_docker):
    """The capture must keep running for capture_drain seconds after SIPp exits."""
    events = []
    cfg = RunConfig(scenario="options", target="127.0.0.1", runs_dir=str(tmp_path), capture_drain=1.5)
    with patch.object(SIPpDockerExecutor, "run", lambda self, console_log=None: events.append("sipp") or True), \
         patch("batchstack.runner.CaptureDockerExecutor.run", return_value=True), \
         patch.object(TestRun, "_wait_for_capture", return_value=None), \
         patch("batchstack.runner.time.sleep", side_effect=lambda s: events.append(("sleep", s))), \
         patch("batchstack.runner.stop_capture_container", side_effect=lambda *a, **k: events.append("stop")), \
         patch("batchstack.runner.subprocess.run"):
        TestRun(cfg).execute()
    assert events == ["sipp", ("sleep", 1.5), "stop"]
