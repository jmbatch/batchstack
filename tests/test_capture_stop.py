from unittest.mock import patch, MagicMock
from batchstack.networktools.capture_docker import stop_capture_container

@patch("subprocess.run")
def test_stop_capture_container_success(mock_run):
    mock_p = MagicMock()
    mock_p.returncode = 0
    mock_run.return_value = mock_p

    assert stop_capture_container("cap-sip", timeout=5) is True
    args = mock_run.call_args[0][0]
    assert args[:3] == ["docker", "stop", "-t"]
    assert "cap-sip" in args

@patch("subprocess.run")
def test_stop_capture_container_failure(mock_run):
    import subprocess
    mock_run.side_effect = subprocess.CalledProcessError(returncode=1, cmd="docker stop cap-sip")

    assert stop_capture_container("cap-sip") is False
