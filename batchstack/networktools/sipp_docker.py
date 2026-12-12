from pathlib import Path
from typing import List, Optional

from .docker_utils import run_foreground, run_id

BUNDLED_SCENARIO_DIR = Path(__file__).resolve().parent.parent / "sipp_scenarios"

# SIPp exit codes (see SIPp docs, "Exit codes")
SIPP_EXIT_CODES = {
    0: "all calls successful",
    1: "at least one call failed",
    97: "exit on internal command",
    99: "normal exit without calls processed",
    254: "fatal error binding a socket",
    255: "fatal error",
}


def list_bundled_scenarios() -> List[str]:
    return sorted(p.stem for p in BUNDLED_SCENARIO_DIR.glob("*.xml"))


def resolve_scenario(name_or_path: str) -> Path:
    """
    Accept either a path to a scenario XML, or the name of a bundled scenario
    (with or without .xml), e.g. "options" or "uas_options.xml".
    """
    p = Path(name_or_path).expanduser()
    if p.is_file():
        return p.resolve()
    bundled = BUNDLED_SCENARIO_DIR / (p.name if p.suffix == ".xml" else f"{p.name}.xml")
    if p.parent == Path(".") and bundled.is_file():
        return bundled
    available = ", ".join(list_bundled_scenarios()) or "(none)"
    raise FileNotFoundError(
        f"Scenario not found: {name_or_path}. Pass a path or a bundled name: {available}"
    )


class SIPpDockerExecutor:
    def __init__(
        self,
        scenario_path: str,
        target_ip: Optional[str] = None,          # required for UAC, ignored for UAS
        local_port: Optional[int] = None,
        transport: str = "u1",
        call_duration: Optional[int] = None,      # -d (ms); only meaningful for scenarios with <pause/>
        call_rate: int = 1,
        call_count: Optional[int] = 1,            # -m; None/0 = unlimited (useful for a UAS)
        service: Optional[str] = None,            # -s: [service], the Request-URI user part
        docker_image: str = "batchstack/sipp:latest",
        is_uac: bool = True,
        extra_args: Optional[List[str]] = None,
        network: Optional[str] = "host",          # "host", "bridge", or a named Docker network
        container_name: Optional[str] = None,
        trace_dir_host: Optional[str] = "./captures/sipp_logs",
        enable_traces: bool = True,
        quiet: bool = False,                      # don't echo the docker command
    ):
        self.quiet = quiet
        self.scenario_path = resolve_scenario(scenario_path)
        if is_uac and not target_ip:
            raise ValueError("target_ip is required for a UAC scenario")
        self.target_ip = target_ip
        self.local_port = local_port
        self.transport = transport
        self.call_duration = call_duration
        self.call_rate = call_rate
        self.call_count = call_count
        self.service = service
        self.docker_image = docker_image
        self.is_uac = is_uac
        self.extra_args = extra_args or []
        self.network = network

        rid = run_id()
        role = "uac" if is_uac else "uas"
        self.container_name = container_name or f"batchstack-sipp-{role}-{rid}"
        self.trace_prefix = f"{self.scenario_path.stem}_{rid}"

        self.enable_traces = enable_traces
        self.trace_dir_host = Path(trace_dir_host).resolve() if trace_dir_host else None
        if self.enable_traces and self.trace_dir_host:
            self.trace_dir_host.mkdir(parents=True, exist_ok=True)

        self._container_scen_dir = "/scenarios"
        self._container_scen_file = f"{self._container_scen_dir}/{self.scenario_path.name}"
        self._container_trace_dir = "/traces"

        self.returncode: Optional[int] = None
        self.interrupted = False

    @property
    def traces_enabled(self) -> bool:
        return bool(self.enable_traces and self.trace_dir_host)

    def build_command(self) -> List[str]:
        cmd = ["docker", "run", "--rm", "--init", "--name", self.container_name]

        if self.network:
            cmd += ["--network", self.network]

        cmd += ["-v", f"{self.scenario_path.parent}:{self._container_scen_dir}:ro"]
        if self.traces_enabled:
            cmd += ["-v", f"{self.trace_dir_host}:{self._container_trace_dir}:rw"]
            cmd += ["-w", self._container_trace_dir]

        cmd += [self.docker_image, "-sf", self._container_scen_file]

        if self.is_uac:
            cmd += [self.target_ip, "-r", str(self.call_rate)]
            if self.service:
                cmd += ["-s", self.service]
            if self.call_duration:
                cmd += ["-d", str(self.call_duration)]

        cmd += ["-t", self.transport]
        if self.call_count:
            cmd += ["-m", str(self.call_count)]
        if self.local_port:
            cmd += ["-p", str(self.local_port)]

        # no interactive keyboard control; we are not attached to a TTY
        cmd += ["-nostdin"]

        if self.traces_enabled:
            t = f"{self._container_trace_dir}/{self.trace_prefix}"
            cmd += ["-trace_msg", "-message_file", f"{t}_messages.log"]
            cmd += ["-trace_err", "-error_file", f"{t}_errors.log"]
            cmd += ["-trace_shortmsg", "-shortmessage_file", f"{t}_shortmessages.csv"]
            cmd += ["-trace_stat", "-stf", f"{t}_stats.csv"]

        cmd += self.extra_args
        return cmd

    def run(self, console_log: Optional[Path] = None) -> bool:
        """Run SIPp to completion. console_log, if given, captures SIPp's screen output."""
        cmd = self.build_command()
        if not self.quiet:
            print(f"[+] Running SIPp Docker command:\n{' '.join(cmd)}")
        if console_log:
            with open(console_log, "w") as f:
                rc, interrupted = run_foreground(cmd, self.container_name, stdout=f)
        else:
            rc, interrupted = run_foreground(cmd, self.container_name)
        self.returncode = rc
        self.interrupted = interrupted
        if rc is None:
            return False
        if rc != 0:
            if not self.quiet:
                meaning = SIPP_EXIT_CODES.get(rc, "docker/SIPp error")
                print(f"[!] SIPp exited with {rc}: {meaning}")
            return False
        return True
