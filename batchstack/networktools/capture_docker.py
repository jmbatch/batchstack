import subprocess
from pathlib import Path
from typing import Optional, List
from datetime import datetime

class CaptureDockerExecutor:
    """
    Runs a tcpdump capture in a Docker container using the batchstack/capture image.
    """
    def __init__(
        self,
        iface: str = "any",
        bpf_filter: Optional[str] = None,
        out_dir_host: str = "./captures",
        out_file_name: Optional[str] = None,
        snaplen: int = 0,                  # 0 = default/full
        immediate_mode: bool = True,       # -U (packet-buffered)
        numeric: bool = True,              # -n (no DNS)
        rotate_seconds: Optional[int] = None,  # tcpdump -G <sec>
        rotate_count: Optional[int] = None,    # tcpdump -W <files>
        use_host_network: bool = True,
        detach: bool = False,
        container_name: Optional[str] = None,
        docker_image: str = "batchstack/capture:latest",
        extra_args: Optional[List[str]] = None,
    ):
        self.iface = iface
        self.bpf_filter = bpf_filter
        self.out_dir_host = Path(out_dir_host).resolve()
        self.out_dir_host.mkdir(parents=True, exist_ok=True)

        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.out_file_name = out_file_name or f"capture-{self.iface}-{ts}.pcapng"
        self.snaplen = snaplen
        self.immediate_mode = immediate_mode
        self.numeric = numeric
        self.rotate_seconds = rotate_seconds
        self.rotate_count = rotate_count
        self.use_host_network = use_host_network
        self.detach = detach
        self.container_name = container_name or f"batchstack-cap-{ts}"
        self.docker_image = docker_image
        self.extra_args = extra_args or []

    @property
    def container_out_path(self) -> str:
        return f"/captures/{self.out_file_name}"

    def build_command(self) -> list[str]:
        cmd = ["docker", "run", "--rm", "--name", self.container_name]

        # host networking is the most reliable for capture
        if self.use_host_network:
            cmd += ["--network", "host"]

        # allow capture; user inside image has dumpcap/tshark caps, but add NET_ADMIN for safety
        cmd += ["--cap-add", "NET_ADMIN"]

        # mount capture directory
        cmd += ["-v", f"{str(self.out_dir_host)}:/captures"]

        # detach if requested
        if self.detach:
            cmd += ["-d"]

        # image and entrypoint (capture-wrapper uses tshark by default; we’ll call tcpdump explicitly)
        cmd += [self.docker_image, "tcpdump"]

        # tcpdump args
        tcpdump_args: list[str] = ["-i", self.iface, "-w", self.container_out_path]

        if self.immediate_mode:
            tcpdump_args.append("-U")
        if self.numeric:
            tcpdump_args.append("-n")
        if self.snaplen and self.snaplen > 0:
            tcpdump_args += ["-s", str(self.snaplen)]
        if self.rotate_seconds:
            # rotate by time; combine with -W for file count if provided
            tcpdump_args += ["-G", str(self.rotate_seconds)]
            if self.rotate_count:
                tcpdump_args += ["-W", str(self.rotate_count)]
            # When rotating by time, tcpdump requires -w with a strftime pattern
            # Adjust filename to include timestamp if -G is used:
            base = self.out_file_name.rsplit(".", 1)
            stem = base[0]
            ext = f".{base[1]}" if len(base) == 2 else ""
            tcpdump_args = [
                "-i", self.iface,
                "-U" if self.immediate_mode else "",
                "-n" if self.numeric else "",
                "-s", str(self.snaplen) if (self.snaplen and self.snaplen > 0) else "",
                "-G", str(self.rotate_seconds),
                "-W", str(self.rotate_count) if self.rotate_count else "",
                "-w", f"/captures/{stem}-%Y%m%d-%H%M%S{ext}"
            ]
            # remove empty strings
            tcpdump_args = [a for a in tcpdump_args if a]

        # BPF filter at the end
        if self.bpf_filter:
            tcpdump_args.append(self.bpf_filter)

        cmd += tcpdump_args

        # any extra docker/tcpdump flags
        cmd += self.extra_args
        return cmd

    def run(self) -> bool:
        cmd = self.build_command()
        print("[+] Running capture container:\n" + " ".join(cmd))
        try:
            subprocess.run(cmd, check=True)
        except subprocess.CalledProcessError as e:
            print(f"[!] capture failed: {e}")
            return False
        return True


def stop_capture_container(name: str, timeout: int = 10) -> bool:
    """
    Stop a running capture container by name. Works with containers started using --detach.
    Note: containers started with --rm will be auto-removed on stop.
    """
    cmd = ["docker", "stop", "-t", str(timeout), name]
    print("[+] Stopping capture container:\n" + " ".join(cmd))
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError as e:
        print(f"[!] Failed to stop container '{name}': {e}")
        return False
    return True
