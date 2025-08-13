import subprocess
from unittest.mock import patch, MagicMock
from batchstack.networktools import SIPpDockerExecutor

@patch("subprocess.run")
def test_sipp_docker_run_success(mock_run):
    # Simulate successful subprocess execution
    mock_process = MagicMock()
    mock_process.returncode = 0
    mock_run.return_value = mock_process

    executor = SIPpDockerExecutor(
        scenario_path="./tests/fake_options.xml",
        target_ip="10.0.0.45",
        call_count=3,
        transport="u1"
    )

    result = executor.run()

    assert result is True
    mock_run.assert_called_once()
    assert "docker" in mock_run.call_args[0][0]
    assert "-sf" in mock_run.call_args[0][0]

@patch("subprocess.run")
def test_sipp_docker_run_failure(mock_run):
    mock_run.side_effect = subprocess.CalledProcessError(
        returncode=1,
        cmd="sipp ...",
        stderr="Simulated failure"
    )

    executor = SIPpDockerExecutor(
        scenario_path="./tests/fake_options.xml",
        target_ip="10.0.0.1",
        call_count=3,
        transport="u1"
    )

    result = executor.run()

    assert result is False

