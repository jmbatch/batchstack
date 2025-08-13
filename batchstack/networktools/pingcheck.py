import subprocess
import ipaddress
import re
from typing import List, Optional

class PingExecutor:
    def __init__(self, targets: str, count: int = 3):
        self.raw_targets = targets
        self.count = count
        self.targets = self._expand_targets()

    def _expand_targets(self) -> List[str]:
        try:
            net = ipaddress.ip_network(self.raw_targets, strict=False)
            return [str(ip) for ip in net.hosts()]
        except ValueError:
            if "," in self.raw_targets:
                return [t.strip() for t in self.raw_targets.split(",")]
            return [self.raw_targets.strip()]

    def _parse_summary(self, output: str) -> dict:
        stats = {
            "sent": 0, "received": 0, "pct": 0.0,
            "min": None, "avg": None, "max": None
        }

        match = re.search(r"(\d+)\s+packets transmitted,\s+(\d+)\s+received", output)
        if match:
            stats["sent"] = int(match.group(1))
            stats["received"] = int(match.group(2))
            stats["pct"] = (stats["received"] / stats["sent"]) * 100 if stats["sent"] else 0

        rtt = re.search(r"rtt min/avg/max/\w+ = ([\d.]+)/([\d.]+)/([\d.]+)", output)
        if rtt:
            stats["min"] = float(rtt.group(1))
            stats["avg"] = float(rtt.group(2))
            stats["max"] = float(rtt.group(3))

        return stats

    def _ping_host(self, host: str) -> dict:
        try:
            result = subprocess.run(
                ["ping", "-c", str(self.count), host],
                capture_output=True,
                text=True,
                check=True
            )
            stats = self._parse_summary(result.stdout)
            return {"host": host, "success": True, **stats}
        except subprocess.CalledProcessError as e:
            # CalledProcessError exposes stdout/stderr on Python 3.8+ when capture_output=True
            # Fall back to .output for compatibility with older patterns.
            out = ""
            if getattr(e, "stdout", None):
                out = e.stdout
            elif getattr(e, "output", None):
                out = e.output
            elif getattr(e, "stderr", None):
                out = e.stderr
            stats = self._parse_summary(out or "")
            return {"host": host, "success": False, **stats}

    def run(self) -> List[dict]:
        return [self._ping_host(host) for host in self.targets]
