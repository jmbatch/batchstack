import os
import subprocess
from pathlib import Path
from typing import Optional

# class SIPpDockerExecutor:
#     def __init__(
#         self,
#         scenario_path: str,
#         target_ip: str,
#         local_port: Optional[int] = None,
#         transport: str = "u1",
#         call_duration: int = 6000,
#         call_rate: int = 1,
#         call_count: int = 1,
#         caller_number: str = "1000",
#         docker_image: str = "batchstack/sipp:latest",
#         is_uac: bool = True,
#         extra_args: Optional[list] = None,
#     ):
#         self.scenario_path = Path(scenario_path).resolve()
#         self.target_ip = target_ip
#         self.local_port = local_port
#         self.transport = transport
#         self.call_duration = call_duration
#         self.call_rate = call_rate
#         self.call_count = call_count
#         self.caller_number = caller_number
#         self.docker_image = docker_image
#         self.is_uac = is_uac
#         self.extra_args = extra_args or []

#     def build_command(self) -> list:
#         container_name = f"sipp_uac" if self.is_uac else "sipp_uas"
#         cmd = [
#             "docker", "run", "--rm",
#             "--name", container_name,
#             "-v", f"{self.scenario_path.parent}:/scenarios",
#             self.docker_image,
#             "-sf", f"/scenarios/{self.scenario_path.name}",
#         ]

#         if self.is_uac:
#             cmd += [
#                 self.target_ip,
#                 "-s", self.caller_number,
#                 "-d", str(self.call_duration),
#                 "-t", self.transport,
#                 "-r", str(self.call_rate),
#                 "-m", str(self.call_count),
#             ]
#         else:
#             cmd += ["-t", self.transport]

#         if self.local_port:
#             cmd += ["-p", str(self.local_port)]

#         cmd += self.extra_args
#         return cmd

#     def run(self):
#         cmd = self.build_command()
#         print(f"[+] Running SIPp Docker command:\n{' '.join(cmd)}")
#         try:
#             subprocess.run(cmd, check=True)
#         except subprocess.CalledProcessError as e:
#             print(f"[!] SIPp execution failed: {e}")
#             return False
#         return True


def sip_ping_docker(
    target: str,
    count: int = 3,
    port: int = 5060,
    transport: str = "u1",
    scenario_path: str = "./sipp_scenarios/options.xml",
    docker_image: str = "batchstack/sipp:latest"
) -> dict:
    scenario_host_path = Path(scenario_path).resolve()
    scenario_container_path = "/scenarios/options.xml"

    cmd = [
        "docker", "run", "--rm",
        "-v", f"{scenario_host_path.parent}:/scenarios",
        docker_image,
        target,
        "-sf", scenario_container_path,
        "-p", "5060",
        "-m", str(count),
        "-s", target,
        "-trace_err",
        "-trace_msg",
        "-nostdin",
        "-t", transport
    ]

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        success = result.returncode == 0
        return {
            "host": target,
            "port": port,
            "transport": transport,
            "count": count,
            "success": success,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "exit_code": result.returncode
        }
    except subprocess.TimeoutExpired:
        return {"host": target, "success": False, "error": "SIPp timed out"}
    except FileNotFoundError:
        return {"host": target, "success": False, "error": "Docker or SIPp container not found"}
