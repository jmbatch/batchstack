import typer
from rich.console import Console
from rich.table import Table
from batchstack.networktools.capture_docker import CaptureDockerExecutor, stop_capture_container

app = typer.Typer()
console = Console()

@app.command("start")
def start(
    iface: str = typer.Option("any", help="Interface (e.g., any, eth0)"),
    bpf: str = typer.Option(None, "--filter", "-f", help='BPF filter, e.g. \'udp port 5060 or portrange 16384-32767\''),
    out_dir: str = typer.Option("./captures", help="Host directory to store PCAPs"),
    out_file: str = typer.Option(None, help="Output file name (default is timestamped)"),
    snaplen: int = typer.Option(0, help="Snap length (bytes). 0 = default/full"),
    rotate_seconds: int = typer.Option(None, help="Rotate files every N seconds (tcpdump -G)"),
    rotate_count: int = typer.Option(None, help="Keep at most N rotated files (tcpdump -W)"),
    host_network: bool = typer.Option(True, "--host-network/--no-host-network", help="Use Docker host networking"),
    detach: bool = typer.Option(False, "--detach", "-d", help="Run container in background"),
    name: str = typer.Option(None, "--name", help="Container name override"),
):
    """
    Start a tcpdump capture in a Docker container and write PCAPs under out_dir.
    """

    exec_ = CaptureDockerExecutor(
        iface=iface,
        bpf_filter=bpf,
        out_dir_host=out_dir,
        out_file_name=out_file,
        snaplen=snaplen,
        rotate_seconds=rotate_seconds,
        rotate_count=rotate_count,
        use_host_network=host_network,
        detach=detach,
        container_name=name,
    )

    ok = exec_.run()

    table = Table(title="Capture Status")
    table.add_column("Container")
    table.add_column("Interface")
    table.add_column("Output")
    table.add_column("Detached")
    table.add_column("Status")

    status = "[green]RUNNING[/green]" if ok else "[red]FAILED[/red]"
    table.add_row(exec_.container_name, iface, str(exec_.out_dir_host / exec_.out_file_name), str(detach), status)
    console.print(table)

    if detach and ok:
        console.print(f"[cyan]Stop with:[/cyan] docker stop {exec_.container_name}")

@app.command("stop")
def stop(
    name: str = typer.Argument(..., help="Container name to stop (use --name when starting to set explicitly)"),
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