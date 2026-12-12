import subprocess
from pathlib import Path
from typing import List, Optional

from .docker_utils import run_foreground, run_id


class CaptureDockerExecutor:
    """
    Runs a packet capture with dumpcap inside the batchstack/capture image.

    dumpcap is the only binary in the image with capture capabilities (setcap), so it is
    what we run as the non-root container user. It writes pcapng natively and handles
    ring-buffer rotation itself (-b duration:N / -b files:N).
    """

    def __init__(
        self,
        iface: str = "any",
        bpf_filter: Optional[str] = None,
        out_dir_host: str = "./captures",
        out_file_name: Optional[str] = None,
        snaplen: int = 0,                       # 0 = dumpcap default (full packet)
        rotate_seconds: Optional[int] = None,   # dumpcap -b duration:N
        rotate_count: Optional[int] = None,     # dumpcap -b files:N (ring buffer size)
        network: Optional[str] = "host",        # "host", "bridge", or a named Docker network
        detach: bool = False,
        container_name: Optional[str] = None,
        docker_image: str = "batchstack/capture:latest",
        extra_args: Optional[List[str]] = None,
        remove: bool = True,                    # --rm; turn off to read `docker logs` after a failure
        quiet: bool = False,                    # don't echo the docker command
    ):
        self.iface = iface
        self.bpf_filter = bpf_filter
        self.out_dir_host = Path(out_dir_host).resolve()
        self.out_dir_host.mkdir(parents=True, exist_ok=True)

        rid = run_id()
        self.out_file_name = out_file_name or f"capture-{iface}-{rid}.pcapng"
        self.snaplen = snaplen
        self.rotate_seconds = rotate_seconds
        self.rotate_count = rotate_count
        self.network = network
        self.detach = detach
        self.container_name = container_name or f"batchstack-cap-{rid}"
        self.docker_image = docker_image
        self.extra_args = extra_args or []
        self.remove = remove
        self.quiet = quiet

    @property
    def container_out_path(self) -> str:
        return f"/captures/{self.out_file_name}"

    @property
    def host_out_path(self) -> Path:
        """Host path of the output file. With rotation, dumpcap inserts _NNNNN_<timestamp> before the extension."""
        return self.out_dir_host / self.out_file_name

    def build_command(self) -> List[str]:
        cmd = ["docker", "run"] + (["--rm"] if self.remove else []) + ["--init", "--name", self.container_name]

        if self.network:
            cmd += ["--network", self.network]

        # dumpcap has file caps for NET_RAW/NET_ADMIN; NET_ADMIN must be in the container's bounding set
        cmd += ["--cap-add", "NET_ADMIN", "--cap-add", "NET_RAW"]
        cmd += ["-v", f"{self.out_dir_host}:/captures"]

        if self.detach:
            cmd += ["-d"]

        cmd += ["--entrypoint", "dumpcap", self.docker_image]

        args: List[str] = ["-i", self.iface, "-w", self.container_out_path, "-q"]
        if self.snaplen and self.snaplen > 0:
            args += ["-s", str(self.snaplen)]
        if self.rotate_seconds:
            args += ["-b", f"duration:{self.rotate_seconds}"]
        if self.rotate_count:
            args += ["-b", f"files:{self.rotate_count}"]
        if self.bpf_filter:
            args += ["-f", self.bpf_filter]

        return cmd + args + self.extra_args

    def run(self) -> bool:
        cmd = self.build_command()
        if not self.quiet:
            print("[+] Running capture container:\n" + " ".join(cmd))
        # a detached `docker run` only prints the container ID; keep that out of quiet output
        out = subprocess.DEVNULL if (self.quiet and self.detach) else None
        rc, interrupted = run_foreground(cmd, self.container_name, stdout=out)
        if rc is None:
            return False
        if interrupted:
            # Ctrl+C is the normal way to end a foreground capture
            return True
        if rc != 0:
            print(f"[!] capture failed (exit {rc})")
            return False
        return True


def stop_capture_container(name: str, timeout: int = 10, quiet: bool = False) -> bool:
    """
    Stop a running capture container by name. Works with containers started using --detach.
    Containers are started with --rm, so they are removed once stopped.
    """
    cmd = ["docker", "stop", "-t", str(timeout), name]
    if not quiet:
        print("[+] Stopping capture container:\n" + " ".join(cmd))
    try:
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL if quiet else None)
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"[!] Failed to stop container '{name}': {e}")
        return False
    return True
