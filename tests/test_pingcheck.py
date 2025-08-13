import pytest
from unittest.mock import patch, Mock
from batchstack.networktools import PingExecutor

MOCK_PING_OUTPUT = """
PING 8.8.8.8 (8.8.8.8) 56(84) bytes of data.
64 bytes from 8.8.8.8: icmp_seq=1 ttl=118 time=14.3 ms
64 bytes from 8.8.8.8: icmp_seq=2 ttl=118 time=14.4 ms
64 bytes from 8.8.8.8: icmp_seq=3 ttl=118 time=14.2 ms

--- 8.8.8.8 ping statistics ---
3 packets transmitted, 3 received, 0% packet loss, time 2002ms
rtt min/avg/max/mdev = 14.2/14.3/14.4/0.1 ms
"""

@patch("subprocess.run")
def test_ping_single_host_success(mock_run):
    mock_process = Mock()
    mock_process.stdout = MOCK_PING_OUTPUT
    mock_process.returncode = 0
    mock_run.return_value = mock_process

    executor = PingExecutor(targets="8.8.8.8", count=3)
    results = executor.run()

    assert len(results) == 1
    result = results[0]

    assert result["host"] == "8.8.8.8"
    assert result["success"] is True
    assert result["sent"] == 3
    assert result["received"] == 3
    assert result["pct"] == 100.0
    assert result["avg"] == pytest.approx(14.3, rel=1e-2)
