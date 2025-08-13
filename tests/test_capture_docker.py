from unittest.mock import patch, MagicMock
from batchstack.networktools.capture_docker import CaptureDockerExecutor

@patch("subprocess.run")
def test_capture_builds_cmd_and_runs(mock_run):
    mock_p = MagicMock()
    mock_p.returncode = 0
    mock_run.return_value = mock_p

    exec_ = CaptureDockerExecutor(
        iface="any",
        bpf_filter="udp port 5060",
        out_dir_host="./captures",
        use_host_network=True,
        detach=False,
    )

    cmd = exec_.build_command()
    assert "docker" in cmd and "tcpdump" in cmd
    assert "--network" in cmd and "host" in cmd
    assert "-i" in cmd and "any" in cmd
    assert "-w" in cmd and "/captures/" in " ".join(cmd)

    assert exec_.run() is True
