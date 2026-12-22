from unittest.mock import MagicMock, patch

from batchstack.networktools.capture_docker import CaptureDockerExecutor


def _exec(tmp_path, **kw):
    return CaptureDockerExecutor(out_dir_host=str(tmp_path), **kw)


def _after_image(cmd, image="batchstack/capture:latest"):
    return cmd[cmd.index(image) + 1:]


def test_uses_dumpcap_entrypoint_and_host_network(tmp_path):
    cmd = _exec(tmp_path, bpf_filter="udp port 5060").build_command()
    assert cmd[:3] == ["docker", "run", "--rm"]
    assert cmd[cmd.index("--entrypoint") + 1] == "dumpcap"
    assert cmd[cmd.index("--network") + 1] == "host"
    args = _after_image(cmd)
    assert args[args.index("-i") + 1] == "any"
    assert args[args.index("-f") + 1] == "udp port 5060"
    assert args[args.index("-w") + 1].startswith("/captures/") and args[args.index("-w") + 1].endswith(".pcapng")
    assert "tcpdump" not in cmd


def test_rotation_uses_ring_buffer_and_no_dangling_flags(tmp_path):
    # regression: snaplen=0 + rotation used to produce "-s -G 60"
    cmd = _exec(tmp_path, rotate_seconds=60, rotate_count=10).build_command()
    args = _after_image(cmd)
    assert "" not in cmd
    assert "-s" not in args
    assert ["-b", "duration:60"] == args[args.index("-b"):args.index("-b") + 2]
    assert "files:10" in args


def test_snaplen_and_no_host_network(tmp_path):
    cmd = _exec(tmp_path, snaplen=256, network=None).build_command()
    assert "--network" not in cmd
    args = _after_image(cmd)
    assert args[args.index("-s") + 1] == "256"


def test_unique_container_names(tmp_path):
    assert _exec(tmp_path).container_name != _exec(tmp_path).container_name


@patch("subprocess.Popen")
def test_run_success_and_failure(mock_popen, tmp_path):
    proc = MagicMock()
    mock_popen.return_value = proc
    proc.wait.return_value = 0
    assert _exec(tmp_path).run() is True
    proc.wait.return_value = 1
    assert _exec(tmp_path).run() is False


@patch("subprocess.Popen")
def test_ctrl_c_waits_for_clean_exit(mock_popen, tmp_path):
    proc = MagicMock()
    proc.wait.side_effect = [KeyboardInterrupt(), 0]
    mock_popen.return_value = proc
    assert _exec(tmp_path).run() is True
    assert proc.wait.call_args.kwargs == {"timeout": 15}
    proc.kill.assert_not_called()
