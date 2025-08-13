from pathlib import Path
import subprocess
from typing import Optional, List

class SIPpDockerExecutor:
    def __init__(
        self,
        scenario_path: str,
        target_ip: str,
        local_port: Optional[int] = None,
        transport: str = "u1",
        call_duration: int = 6000,
        call_rate: int = 1,
        call_count: int = 1,
        caller_number: str = "1000",
        docker_image: str = "batchstack/sipp:latest",
        is_uac: bool = True,
        extra_args: Optional[List[str]] = None,
        use_host_network: bool = False,
        container_name: Optional[str] = None,
        trace_dir_host: Optional[str] = "./captures/sipp_logs",   # NEW
        enable_traces: bool = True,                               # NEW
    ):
        self.scenario_path = Path(scenario_path).resolve()
        self.target_ip = target_ip
        self.local_port = local_port
        self.transport = transport
        self.call_duration = call_duration
        self.call_rate = call_rate
        self.call_count = call_count
        self.caller_number = caller_number
        self.docker_image = docker_image
        self.is_uac = is_uac
        self.extra_args = extra_args or []
        self.use_host_network = use_host_network
        self.container_name = container_name or ("sipp_uac" if is_uac else "sipp_uas")
        self.enable_traces = enable_traces
        self.trace_dir_host = Path(trace_dir_host).resolve() if trace_dir_host else None
        if self.trace_dir_host:
            self.trace_dir_host.mkdir(parents=True, exist_ok=True)

        if not self.scenario_path.exists():
            raise FileNotFoundError(f"Scenario not found: {self.scenario_path}")

        # in-container mount target for scenario dir
        self._container_scen_dir = "/scenarios"
        self._container_scen_file = f"{self._container_scen_dir}/{self.scenario_path.name}"
        self._container_trace_dir = "/traces"

    def build_command(self) -> list[str]:
        cmd = ["docker", "run", "--rm", "--name", self.container_name]

        if self.use_host_network:
            cmd += ["--network", "host"]

        # scenarios (read-only)
        cmd += ["-v", f"{self.scenario_path.parent}:{self._container_scen_dir}:ro"]

        # traces/logs mount (read-write), only if tracing enabled
        # default trace flags unless disabled
        if self.enable_traces and self.trace_dir_host:
            cmd += ["-v", f"{str(self.trace_dir_host)}:{self._container_trace_dir}:rw"]
            cmd += ["-w", self._container_trace_dir]  # make SIPp write logs here

        cmd += [self.docker_image, "-sf", self._container_scen_file]

        if self.is_uac:
            cmd += [
                self.target_ip,
                "-s", self.caller_number,
                "-d", str(self.call_duration),
                "-t", self.transport,
                "-r", str(self.call_rate),
                "-m", str(self.call_count),
            ]
        else:
            cmd += ["-t", self.transport]

        if self.local_port:
            cmd += ["-p", str(self.local_port)]

        if self.enable_traces and self.trace_dir_host:
            cmd += ["-trace_msg", "-message_file", f"{self._container_trace_dir}/options_messages.log"]
            cmd += ["-trace_err", "-error_file", f"{self._container_trace_dir}/options_errors.log"]
            cmd += ["-trace_shortmsg", "-shortmessage_file", f"{self._container_trace_dir}/options_shortmessages.csv"]

        # any extra args last
        cmd += self.extra_args
        return cmd

    def run(self) -> bool:
        cmd = self.build_command()
        print(f"[+] Running SIPp Docker command:\n{' '.join(cmd)}")
        try:
            subprocess.run(cmd, check=True)
        except subprocess.CalledProcessError as e:
            print(f"[!] SIPp execution failed: {e}")
            return False
        return True
