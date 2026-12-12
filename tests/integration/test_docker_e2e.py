"""
End-to-end tests against real containers. Need Docker plus images built with
./batchstack/docker/build.sh; skipped otherwise. Run just these with: pytest -m integration
"""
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
