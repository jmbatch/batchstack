"""
Orchestrated test runs: capture + SIPp + results in one self-describing run directory.

    runs/<run-id>_<scenario>/
      manifest.json          what ran, exact commands, image IDs, parsed results, pass/fail
      scenario.xml           copy of the scenario that ran (hash in the manifest)
      capture.pcapng         packets to/from the target for the duration of the run
      capture_sip_stats.txt  tshark -z sip,stat summary of the capture
      report.html            single-file report: summary, timing, RTP quality, SIP ladder diagrams
      sipp/                  SIPp traces (messages, errors, short messages, stats) + console.log
"""
import hashlib
import json
import platform
import shutil
import socket
import subprocess
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import List, Optional

from batchstack.analysis import analyze_capture
from batchstack.networktools.capture_docker import CaptureDockerExecutor, stop_capture_container
from batchstack.networktools.docker_utils import image_id, run_id
from batchstack.networktools.sipp_docker import SIPP_EXIT_CODES, SIPpDockerExecutor, resolve_scenario
from batchstack.report import build_report
from batchstack.results import parse_short_messages, parse_sipp_stats

SIPP_IMAGE = "batchstack/sipp:latest"
CAPTURE_IMAGE = "batchstack/capture:latest"
MANIFEST_SCHEMA = 2  # 2: adds "analysis" (capture SIP/RTP analysis) and "report"
CAPTURE_READY_TIMEOUT = 10.0


@dataclass
class RunConfig:
    scenario: str
    target: str
    count: int = 1
    rate: int = 1
    transport: str = "u1"
    local_port: Optional[int] = 5061
    service: Optional[str] = None
    network: str = "host"
    capture: bool = True
    iface: str = "any"
    capture_filter: Optional[str] = None    # None = derive from target
    capture_drain: float = 2.0              # seconds to keep capturing after SIPp exits
    report: bool = True                     # analyze the capture and write report.html
    runs_dir: str = "./runs"
    sipp_args: List[str] = field(default_factory=list)


def split_target(target: str) -> tuple:
    """'10.0.0.1:5080' -> ('10.0.0.1', 5080); '[::1]:5060' -> ('::1', 5060); bare host -> (host, None)."""
    if target.startswith("["):
        host, _, rest = target[1:].partition("]")
        port = rest[1:] if rest.startswith(":") else ""
    elif target.count(":") == 1:
        host, port = target.split(":")
    else:  # bare hostname/IPv4, or bare IPv6
        host, port = target, ""
    return host, int(port) if port.isdigit() else None


def default_capture_filter(target: str) -> tuple:
    """
    BPF filter scoped to the target: `host <ip>` catches SIP and any RTP to/from it.
    The capture container can't resolve names itself (e.g. Docker DNS names), so resolve
    here; if that fails, fall back to the SIP port. Returns (filter, warning-or-None).
    """
    host, port = split_target(target)
    try:
        ip = socket.getaddrinfo(host, None)[0][4][0]
        return f"host {ip}", None
    except (socket.gaierror, UnicodeError):
        p = port or 5060
        return f"port {p}", f"could not resolve '{host}'; capture filtered on port {p} only (no RTP)"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _pkg_version() -> str:
    try:
        return version("batchstack")
    except PackageNotFoundError:
        return "unknown"


def _container_running(name: str) -> bool:
    p = subprocess.run(
        ["docker", "inspect", "-f", "{{.State.Running}}", name], capture_output=True, text=True
    )
    return p.returncode == 0 and p.stdout.strip() == "true"


def _container_logs(name: str) -> str:
    p = subprocess.run(["docker", "logs", name], capture_output=True, text=True)
    return (p.stdout + p.stderr).strip()


def _capture_tool(run_dir: Path, args: List[str]) -> subprocess.CompletedProcess:
    """Run a Wireshark CLI tool from the capture image against files in run_dir."""
    return subprocess.run(
        ["docker", "run", "--rm", "-v", f"{run_dir}:/captures", CAPTURE_IMAGE, *args],
        capture_output=True, text=True, timeout=120,
    )


class TestRun:
    __test__ = False  # not a pytest test class

    def __init__(self, config: RunConfig):
        self.config = config
        self.run_id = run_id()
        self.scenario_path = resolve_scenario(config.scenario)
        self.run_dir = Path(config.runs_dir).resolve() / f"{self.run_id}_{self.scenario_path.stem}"
        self.manifest: dict = {}
        self._sip_messages: Optional[list] = None

    def _wait_for_capture(self, cap: CaptureDockerExecutor) -> Optional[str]:
        """dumpcap writes the pcapng header once its capture handle is open. Returns an error or None."""
        deadline = time.monotonic() + CAPTURE_READY_TIMEOUT
        while time.monotonic() < deadline:
            if cap.host_out_path.is_file() and cap.host_out_path.stat().st_size > 0:
                return None
            if not _container_running(cap.container_name):
                logs = _container_logs(cap.container_name)
                return f"capture exited before it started: {logs or 'no output'}"
            time.sleep(0.2)
        return f"capture did not start within {CAPTURE_READY_TIMEOUT:.0f}s"

    def execute(self) -> dict:
        cfg = self.config
        started = _now()
        self.run_dir.mkdir(parents=True)
        sipp_dir = self.run_dir / "sipp"
        shutil.copyfile(self.scenario_path, self.run_dir / "scenario.xml")

        m = self.manifest = {
            "schema": MANIFEST_SCHEMA,
            "run_id": self.run_id,
            "status": "error",
            "started_at": started.isoformat(),
            "finished_at": None,
            "duration_s": None,
            "batchstack_version": _pkg_version(),
            "host": platform.node(),
            "config": asdict(cfg),
            "scenario": {
                "source": str(self.scenario_path),
                "copy": "scenario.xml",
                "sha256": _sha256(self.scenario_path),
            },
            "images": {"sipp": image_id(SIPP_IMAGE), "capture": image_id(CAPTURE_IMAGE) if cfg.capture else None},
            "commands": {},
            "capture": None,
            "sipp": None,
            "warnings": [],
            "errors": [],
            "analysis": None,
            "report": None,
            "files": [],
        }

        sipp = SIPpDockerExecutor(
            scenario_path=str(self.scenario_path),
            target_ip=cfg.target,
            local_port=cfg.local_port,
            transport=cfg.transport,
            call_count=cfg.count,
            call_rate=cfg.rate,
            service=cfg.service,
            docker_image=SIPP_IMAGE,
            network=cfg.network,
            container_name=f"batchstack-run-{self.run_id}-sipp",
            trace_dir_host=str(sipp_dir),
            extra_args=cfg.sipp_args,
            quiet=True,
        )
        m["commands"]["sipp"] = sipp.build_command()

        cap: Optional[CaptureDockerExecutor] = None
        if cfg.capture:
            bpf, warn = (cfg.capture_filter, None) if cfg.capture_filter else default_capture_filter(cfg.target)
            if warn:
                m["warnings"].append(warn)
            # Always capture in the host network namespace: it sees host traffic and, for
            # bridge/named networks, the Docker bridge interfaces too.
            cap = CaptureDockerExecutor(
                iface=cfg.iface,
                bpf_filter=bpf,
                out_dir_host=str(self.run_dir),
                out_file_name="capture.pcapng",
                network="host",
                detach=True,
                remove=False,  # keep it so we can read logs if dumpcap fails
                container_name=f"batchstack-run-{self.run_id}-cap",
                docker_image=CAPTURE_IMAGE,
                quiet=True,
            )
            m["commands"]["capture"] = cap.build_command()
            m["capture"] = {"file": "capture.pcapng", "iface": cfg.iface, "filter": bpf}

        try:
            if cap:
                if not cap.run():
                    m["errors"].append("capture container failed to start")
                    return self._finish(started)
                err = self._wait_for_capture(cap)
                if err:
                    m["errors"].append(err)
                    return self._finish(started, cap)

            ok = sipp.run(console_log=sipp_dir / "console.log")
            if cap:
                # libpcap hands packets to dumpcap in batches (up to ~1s late); stopping right
                # away loses the final reply. Also catches late retransmissions.
                time.sleep(cfg.capture_drain)
            rc = sipp.returncode
            m["sipp"] = {
                "exit_code": rc,
                "exit_meaning": SIPP_EXIT_CODES.get(rc, "docker/SIPp error") if rc is not None else "did not run",
            }
            if sipp.interrupted:
                m["status"] = "interrupted"
            else:
                m["status"] = "pass" if ok else "fail"
        except KeyboardInterrupt:
            m["status"] = "interrupted"
        return self._finish(started, cap, sipp)

    def _finish(
        self, started: datetime, cap: Optional[CaptureDockerExecutor] = None,
        sipp: Optional[SIPpDockerExecutor] = None,
    ) -> dict:
        m = self.manifest
        if cap:
            stop_capture_container(cap.container_name, timeout=10, quiet=True)
            subprocess.run(["docker", "rm", "-f", cap.container_name], capture_output=True)
            if cap.host_out_path.is_file() and cap.host_out_path.stat().st_size > 0:
                self._summarize_capture()
                if self.config.report:
                    self._sip_messages = attach_analysis(m, cap.host_out_path)

        if sipp and sipp.traces_enabled:
            prefix = sipp.trace_dir_host / sipp.trace_prefix
            if m.get("sipp") is None:
                m["sipp"] = {}
            m["sipp"]["stats"] = parse_sipp_stats(Path(f"{prefix}_stats.csv"))
            m["sipp"]["messages"] = parse_short_messages(Path(f"{prefix}_shortmessages.csv"))

        self._check_capture_complete()

        finished = _now()
        m["finished_at"] = finished.isoformat()
        m["duration_s"] = round((finished - started).total_seconds(), 3)
        write_outputs(self.run_dir, m, self._sip_messages if self.config.report else None,
                      report=self.config.report)
        return m

    def _check_capture_complete(self) -> None:
        """Every SIP message SIPp logged should be in the capture; fewer packets means we missed some."""
        cap = self.manifest.get("capture") or {}
        msgs = (self.manifest.get("sipp") or {}).get("messages")
        if cap.get("packets") is None or not msgs:
            return
        sip_msgs = sum(
            n for group in (msgs["requests"], msgs["responses"])
            for counts in group.values() for n in counts.values()
        )
        if cap["packets"] < sip_msgs:
            self.manifest["warnings"].append(
                f"capture has {cap['packets']} packets but SIPp logged {sip_msgs} SIP messages; "
                "the capture filter or interface may be missing traffic"
            )

    def _summarize_capture(self) -> None:
        cap_info = self.manifest["capture"]
        try:
            p = _capture_tool(self.run_dir, ["capinfos", "-c", "-M", "-T", "-r", "/captures/capture.pcapng"])
            if p.returncode == 0 and p.stdout.strip():
                cap_info["packets"] = int(p.stdout.strip().split("\t")[-1])
            p = _capture_tool(self.run_dir, ["-r", "/captures/capture.pcapng", "-q", "-z", "sip,stat"])
            if p.returncode == 0:
                (self.run_dir / "capture_sip_stats.txt").write_text(p.stdout)
                cap_info["sip_stats_file"] = "capture_sip_stats.txt"
        except (subprocess.SubprocessError, ValueError) as e:
            self.manifest["warnings"].append(f"capture post-processing failed: {e}")


def attach_analysis(manifest: dict, pcap: Path) -> Optional[list]:
    """Analyze a capture, store the summary under manifest["analysis"], return the SIP messages."""
    a = analyze_capture(pcap)
    sip = a["sip_messages"]
    manifest["analysis"] = {
        "sip_messages": len(sip) if sip is not None else None,
        "calls_seen": len({x["call_id"] for x in sip}) if sip is not None else None,
        "rtp_streams": a["rtp_streams"],
        "errors": a["errors"],
    }
    return sip


def write_outputs(run_dir: Path, manifest: dict, sip_messages: Optional[list], report: bool = True) -> None:
    """Write manifest.json (and report.html) with a files list that includes both."""
    outputs = ["manifest.json"] + (["report.html"] if report else [])
    existing = {str(p.relative_to(run_dir)) for p in run_dir.rglob("*") if p.is_file()}
    manifest["files"] = sorted(existing | set(outputs))
    manifest["report"] = "report.html" if report else None
    (run_dir / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    if report:
        (run_dir / "report.html").write_text(build_report(manifest, sip_messages))


def load_manifest(run_dir: Path) -> dict:
    return json.loads((Path(run_dir) / "manifest.json").read_text())


def rebuild_report(run_dir: Path) -> dict:
    """Re-run capture analysis for an existing run and rewrite its manifest and report."""
    run_dir = Path(run_dir).resolve()
    m = load_manifest(run_dir)
    sip = None
    cap = m.get("capture") or {}
    pcap = run_dir / cap["file"] if cap.get("file") else None
    if pcap and pcap.is_file() and pcap.stat().st_size > 0:
        sip = attach_analysis(m, pcap)
    m["schema"] = MANIFEST_SCHEMA
    write_outputs(run_dir, m, sip)
    return m
