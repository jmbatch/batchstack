from unittest.mock import patch

from typer.testing import CliRunner

from batchstack.main import app

runner = CliRunner()


@patch("batchstack.cli.sipcheck.preflight", return_value=None)
@patch("batchstack.networktools.sipp_docker.SIPpDockerExecutor.run", return_value=True)
def test_sipcheck_default_scenario_resolves(_run, _pf, tmp_path):
    # regression: default scenario used to be a non-existent absolute path
    r = runner.invoke(app, ["sipcheck", "docker", "10.0.0.45", "--trace-dir", str(tmp_path)])
    assert r.exit_code == 0, r.output
    assert "options.xml" in r.output


@patch("batchstack.cli.sipcheck.preflight", return_value=None)
@patch("batchstack.networktools.sipp_docker.SIPpDockerExecutor.run", return_value=False)
def test_sipcheck_failure_exits_nonzero(_run, _pf, tmp_path):
    r = runner.invoke(app, ["sipcheck", "docker", "10.0.0.45", "--trace-dir", str(tmp_path)])
    assert r.exit_code == 1


@patch("batchstack.cli.sipcheck.preflight", return_value="Docker image 'x' not found.")
def test_sipcheck_preflight_error(_pf, tmp_path):
    r = runner.invoke(app, ["sipcheck", "docker", "10.0.0.45", "--trace-dir", str(tmp_path)])
    assert r.exit_code == 2 and "not found" in r.output


def test_sipcheck_unknown_scenario(tmp_path):
    r = runner.invoke(app, ["sipcheck", "docker", "10.0.0.45", "--scenario", "nope", "--trace-dir", str(tmp_path)])
    assert r.exit_code == 2 and "uas_options" in r.output


@patch("batchstack.cli.sipcheck.preflight", return_value=None)
@patch("batchstack.networktools.sipp_docker.SIPpDockerExecutor.run", return_value=True)
def test_sipcheck_uas(_run, _pf, tmp_path):
    r = runner.invoke(app, ["sipcheck", "uas", "--count", "1", "--trace-dir", str(tmp_path)])
    assert r.exit_code == 0, r.output


@patch("batchstack.cli.capture.preflight", return_value=None)
@patch("batchstack.networktools.capture_docker.CaptureDockerExecutor.run", return_value=False)
def test_capture_failure_exits_nonzero(_run, _pf, tmp_path):
    r = runner.invoke(app, ["capture", "start", "--out-dir", str(tmp_path)])
    assert r.exit_code == 1


def _completed(rc, stderr=""):
    import subprocess
    return subprocess.CompletedProcess([], rc, stdout="", stderr=stderr)


@patch("shutil.which", return_value="/usr/bin/docker")
@patch("subprocess.run")
def test_preflight_distinguishes_missing_image_from_broken_docker(mock_run, _which):
    from batchstack.networktools.docker_utils import preflight

    mock_run.return_value = _completed(0)
    assert preflight("img") is None
    mock_run.return_value = _completed(1, "Error: No such image: img")
    assert "not found" in preflight("img")
    mock_run.return_value = _completed(1, "Cannot connect to the Docker daemon at unix:///var/run/docker.sock")
    assert preflight("img").startswith("Docker is not usable: Cannot connect")
