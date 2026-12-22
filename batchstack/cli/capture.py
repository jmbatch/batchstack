from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from batchstack.networktools.capture_docker import CaptureDockerExecutor, stop_capture_container
from batchstack.networktools.docker_utils import preflight

app = typer.Typer(no_args_is_help=True)
console = Console()

IMAGE = "batchstack/capture:latest"


@app.command("start")
def start(
    iface: str = typer.Option("any", help="Interface (e.g., any, eth0)"),
    bpf: Optional[str] = typer.Option(
        None, "--filter", "-f", help="BPF filter, e.g. 'udp port 5060 or portrange 16384-32767'"
    ),
    out_dir: str = typer.Option("./captures", help="Host directory to store pcapng files"),
    out_file: Optional[str] = typer.Option(None, help="Output file name (default is timestamped)"),
    snaplen: int = typer.Option(0, help="Snap length (bytes). 0 = full packets"),
    rotate_seconds: Optional[int] = typer.Option(None, help="Start a new file every N seconds"),
    rotate_count: Optional[int] = typer.Option(None, help="Ring buffer: keep at most N files"),
    network: str = typer.Option(
        "host", help="Docker network: 'host' (default; sees the host's interfaces), 'bridge', or a named network"
    ),
    detach: bool = typer.Option(False, "--detach", "-d", help="Run container in background"),
    name: Optional[str] = typer.Option(None, "--name", help="Container name override"),
):
    """
    Capture packets with dumpcap in a Docker container, writing pcapng under OUT_DIR.
    In the foreground, press Ctrl+C to stop.
    """
    err = preflight(IMAGE)
    if err:
        console.print(f"[red]{err}[/red]")
        raise typer.Exit(2)

    exec_ = CaptureDockerExecutor(
        iface=iface,
        bpf_filter=bpf,
        out_dir_host=out_dir,
        out_file_name=out_file,
        snaplen=snaplen,
        rotate_seconds=rotate_seconds,
        rotate_count=rotate_count,
        network=network,
        detach=detach,
        container_name=name,
        docker_image=IMAGE,
    )

    ok = exec_.run()

    table = Table(title="Capture Status")
    for col in ("Container", "Interface", "Output", "Detached", "Status"):
        table.add_column(col)
    if not ok:
        status = "[red]FAILED[/red]"
    elif detach:
        status = "[green]RUNNING[/green]"
    else:
        status = "[green]DONE[/green]"
    out = str(exec_.host_out_path)
    if rotate_seconds or rotate_count:
        out += " (rotated: _NNNNN_<timestamp> suffixes)"
    table.add_row(exec_.container_name, iface, out, str(detach), status)
    console.print(table)

    if not ok:
        raise typer.Exit(1)
    if detach:
        console.print(f"[cyan]Stop with:[/cyan] batchstack capture stop {exec_.container_name}")


@app.command("stop")
def stop(
    name: str = typer.Argument(..., help="Container name to stop (shown by `capture start --detach`)"),
    timeout: int = typer.Option(10, help="Seconds to wait before killing the container"),
):
    """
    Stop a detached capture container by name.
    """
    ok = stop_capture_container(name=name, timeout=timeout)

    table = Table(title="Capture Stop")
    table.add_column("Container")
    table.add_column("Timeout (s)", justify="right")
    table.add_column("Status")

    status = "[green]STOPPED[/green]" if ok else "[red]FAILED[/red]"
    table.add_row(name, str(timeout), status)
    console.print(table)
    if not ok:
        raise typer.Exit(1)
