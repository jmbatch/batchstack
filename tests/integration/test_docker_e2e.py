"""
End-to-end tests against real containers. Need Docker plus images built with
./batchstack/docker/build.sh; skipped otherwise. Run just these with: pytest -m integration

Set BATCHSTACK_REQUIRE_DOCKER=1 (CI does) to fail instead of skip, so a broken image
build can't turn into a silently green run.
"""
import os
import secrets
import subprocess
import time

import pytest

from batchstack.networktools.capture_docker import CaptureDockerExecutor
from batchstack.networktools.docker_utils import preflight
from batchstack.networktools.sipp_docker import SIPpDockerExecutor

SIPP_IMAGE = "batchstack/sipp:latest"
CAPTURE_IMAGE = "batchstack/capture:latest"
PCAPNG_MAGIC = b"\x0a\x0d\x0d\x0a"

pytestmark = pytest.mark.integration


def _require(image):
    err = preflight(image)
    if err:
        if os.environ.get("BATCHSTACK_REQUIRE_DOCKER") == "1":
            pytest.fail(f"Docker required but unavailable: {err}")
        pytest.skip(err)


@pytest.fixture
def docker_network():
    _require(SIPP_IMAGE)
    name = f"batchstack-it-{secrets.token_hex(3)}"
    subprocess.run(["docker", "network", "create", name], check=True, capture_output=True)
    yield name
    subprocess.run(["docker", "network", "rm", name], capture_output=True)


def test_sipp_options_uac_to_uas(docker_network, tmp_path):
    uas = SIPpDockerExecutor(
        scenario_path="uas_options", is_uac=False, call_count=1, local_port=5060,
        network=docker_network, trace_dir_host=str(tmp_path / "uas"),
    )
    uas_proc = subprocess.Popen(uas.build_command())
    try:
        time.sleep(1)  # UDP retransmits (T1=500ms) cover any remaining startup race
        uac = SIPpDockerExecutor(
            scenario_path="options", target_ip=f"{uas.container_name}:5060", call_count=1,
            local_port=5061, network=docker_network, trace_dir_host=str(tmp_path / "uac"),
        )
        assert uac.run() is True, f"UAC failed with exit {uac.returncode}"
        assert uas_proc.wait(timeout=30) == 0
        # traces were written by the container user and land on the host
        assert list((tmp_path / "uac").glob(f"{uac.trace_prefix}_*")), "no UAC trace files"
    finally:
        if uas_proc.poll() is None:
            subprocess.run(["docker", "rm", "-f", uas.container_name], capture_output=True)
            uas_proc.wait(timeout=15)


def test_capture_writes_pcapng(tmp_path):
    _require(CAPTURE_IMAGE)
    ex = CaptureDockerExecutor(
        iface="any", out_dir_host=str(tmp_path),
        extra_args=["-a", "duration:3"],  # dumpcap autostop
    )
    assert ex.run() is True
    out = ex.host_out_path
    assert out.is_file(), f"no capture file at {out}"
    assert out.read_bytes()[:4] == PCAPNG_MAGIC


def test_run_command_end_to_end(docker_network, tmp_path):
    """Full `batchstack run`: capture on the host side of the bridge + SIPp UAC -> UAS container."""
    _require(CAPTURE_IMAGE)
    from batchstack.runner import RunConfig, TestRun

    uas = SIPpDockerExecutor(
        scenario_path="uas_options", is_uac=False, call_count=3, local_port=5060,
        network=docker_network, enable_traces=False,
    )
    uas_proc = subprocess.Popen(uas.build_command(), stdout=subprocess.DEVNULL)
    try:
        time.sleep(1)
        ip = subprocess.run(
            ["docker", "inspect", "-f", "{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}", uas.container_name],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        tr = TestRun(RunConfig(
            scenario="options", target=f"{ip}:5060", count=3, rate=10,
            network=docker_network, runs_dir=str(tmp_path),
        ))
        m = tr.execute()
        assert m["status"] == "pass", m
        assert m["sipp"]["stats"]["calls_successful"] == 3
        assert m["sipp"]["messages"]["response_time"]["count"] == 3
        assert m["capture"]["filter"] == f"host {ip}"
        assert m["capture"]["packets"] >= 6   # 3 OPTIONS + 3 200 OK, seen on the bridge
        assert (tr.run_dir / "capture_sip_stats.txt").read_text().count("200 OK") == 1
        assert m["images"]["sipp"].startswith("sha256:")
    finally:
        if uas_proc.poll() is None:
            subprocess.run(["docker", "rm", "-f", uas.container_name], capture_output=True)
        uas_proc.wait(timeout=15)


def test_analysis_with_real_tshark(tmp_path):
    """Known pcap (3 RTP packets lost, retransmitted INVITE) through the real tshark in the image."""
    _require(CAPTURE_IMAGE)
    from batchstack.analysis import analyze_capture
    from tests.pcapgen import write_pcap

    pcap = tmp_path / "known.pcap"
    write_pcap(pcap)
    a = analyze_capture(pcap)
    assert a["errors"] == []
    assert [m["label"] for m in a["sip_messages"]][:2] == ["OPTIONS", "200 OK"]
    assert sum(m["resend"] for m in a["sip_messages"]) == 1
    lossy = next(s for s in a["rtp_streams"] if s["ssrc"] == "0x1234ABCD")
    assert (lossy["lost"], lossy["problem"]) == (3, True)
