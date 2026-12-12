from unittest.mock import MagicMock, patch

import pytest

from batchstack.networktools import SIPpDockerExecutor
from batchstack.networktools.sipp_docker import list_bundled_scenarios, resolve_scenario

IMAGE = "batchstack/sipp:latest"


def _uac(tmp_path, **kw):
    kw.setdefault("scenario_path", "options")
    kw.setdefault("target_ip", "10.0.0.45")
    return SIPpDockerExecutor(trace_dir_host=str(tmp_path), **kw)


def test_bundled_scenarios_listed():
    assert {"options", "uas_options"} <= set(list_bundled_scenarios())


@pytest.mark.parametrize("name", ["options", "options.xml"])
def test_resolve_bundled_by_name(name):
    p = resolve_scenario(name)
    assert p.name == "options.xml" and p.is_file()


def test_resolve_explicit_path():
    assert resolve_scenario("./tests/fake_options.xml").name == "fake_options.xml"


def test_resolve_unknown_lists_available():
    with pytest.raises(FileNotFoundError, match="options"):
        resolve_scenario("nope")


def test_uac_command(tmp_path):
    ex = _uac(tmp_path, call_count=3, local_port=5061, service="1000")
    cmd = ex.build_command()
    args = cmd[cmd.index(IMAGE) + 1:]
    assert cmd[cmd.index("--network") + 1] == "host"
    assert args[:3] == ["-sf", "/scenarios/options.xml", "10.0.0.45"]
    assert args[args.index("-m") + 1] == "3"
    assert args[args.index("-s") + 1] == "1000"
    assert args[args.index("-p") + 1] == "5061"
    assert "-nostdin" in args
    assert "-d" not in args  # no -d unless asked
    # per-run trace files named after the scenario, not hard-coded "options_"
    msg_file = args[args.index("-message_file") + 1]
    assert msg_file.startswith(f"/traces/{ex.trace_prefix}") and ex.trace_prefix.startswith("options_")
    assert "-trace_stat" in args


def test_uac_requires_target(tmp_path):
    with pytest.raises(ValueError):
        SIPpDockerExecutor(scenario_path="options", trace_dir_host=str(tmp_path))


def test_uas_command(tmp_path):
    ex = SIPpDockerExecutor(
        scenario_path="uas_options", is_uac=False, call_count=None, local_port=5060,
        trace_dir_host=str(tmp_path),
    )
    args = ex.build_command()[ex.build_command().index(IMAGE) + 1:]
    assert args[:2] == ["-sf", "/scenarios/uas_options.xml"]
    assert "-m" not in args and "-r" not in args
    assert ex.container_name.startswith("batchstack-sipp-uas-")


def test_unique_names_per_run(tmp_path):
    a, b = _uac(tmp_path), _uac(tmp_path)
    assert a.container_name != b.container_name
    assert a.trace_prefix != b.trace_prefix


def test_no_traces(tmp_path):
    cmd = _uac(tmp_path, enable_traces=False).build_command()
    assert "-trace_msg" not in cmd and "/traces" not in " ".join(cmd)


@patch("subprocess.Popen")
def test_run_reports_exit_code(mock_popen, tmp_path):
    proc = MagicMock()
    mock_popen.return_value = proc

    proc.wait.return_value = 0
    ex = _uac(tmp_path)
    assert ex.run() is True and ex.returncode == 0

    proc.wait.return_value = 1
    ex = _uac(tmp_path)
    assert ex.run() is False and ex.returncode == 1


@patch("subprocess.Popen", side_effect=FileNotFoundError)
def test_run_without_docker(_mock, tmp_path):
    ex = _uac(tmp_path)
    assert ex.run() is False and ex.returncode is None
