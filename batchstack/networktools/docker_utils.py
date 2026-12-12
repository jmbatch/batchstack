"""Small helpers shared by the Docker-backed executors."""
import secrets
import shutil
import subprocess
from datetime import datetime
from typing import IO, List, Optional, Tuple

BUILD_HINT = "Build the images with: ./batchstack/docker/build.sh"


def run_id() -> str:
    """Timestamp plus a short random suffix, unique enough for container/file names."""
    return f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(2)}"


def run_foreground(
    cmd: List[str], container_name: str, grace: int = 15, stdout: Optional[IO] = None
) -> Tuple[Optional[int], bool]:
    """
    Run an attached `docker run` and wait for it. Returns (returncode, interrupted).

    On Ctrl+C, docker forwards SIGINT into the container (we use --init so PID 1 relays it);
    we then wait up to `grace` seconds for the tool to flush output and exit cleanly, instead
    of letting subprocess.run kill the docker client after 0.25s.
    returncode is None if docker is missing or the container had to be abandoned.
    stdout, if given, receives the container's stdout and stderr (e.g. a log file).
    """
    try:
        proc = subprocess.Popen(cmd, stdout=stdout, stderr=subprocess.STDOUT if stdout else None)
    except FileNotFoundError:
        print("[!] docker not found on PATH")
        return None, False
    try:
        return proc.wait(), False
    except KeyboardInterrupt:
        try:
            return proc.wait(timeout=grace), True
        except subprocess.TimeoutExpired:
            proc.kill()
            print(f"[!] container did not exit; run: docker stop {container_name}")
            return None, True


def preflight(image: str) -> Optional[str]:
    """
    Return an error message if Docker or the image is unavailable, else None.
    Cheap enough to call before every run.
    """
    if shutil.which("docker") is None:
        return "docker CLI not found on PATH (on WSL2, enable Docker Desktop's WSL integration)."
    try:
        p = subprocess.run(
            ["docker", "image", "inspect", image],
            capture_output=True, text=True, timeout=15,
        )
    except subprocess.TimeoutExpired:
        return "Docker daemon did not respond (is Docker running?)."
    if p.returncode != 0:
        out = ((p.stderr or "") + (p.stdout or "")).strip()
        if "no such image" in out.lower():
            return f"Docker image '{image}' not found. {BUILD_HINT}"
        # daemon down, WSL integration off, permissions, ... -- surface Docker's own message
        first = out.splitlines()[0] if out else f"exit {p.returncode}"
        return f"Docker is not usable: {first}"
    return None


def image_id(image: str) -> Optional[str]:
    """Content ID (sha256:...) of a local image, for recording exactly what ran."""
    try:
        p = subprocess.run(
            ["docker", "image", "inspect", "-f", "{{.Id}}", image],
            capture_output=True, text=True, timeout=15,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None
    if p.returncode != 0:
        return None
    return p.stdout.strip() or None
