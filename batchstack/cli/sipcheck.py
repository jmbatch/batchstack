from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from batchstack.networktools import SIPpDockerExecutor
from batchstack.networktools.docker_utils import preflight
from batchstack.networktools.sipp_docker import list_bundled_scenarios

app = typer.Typer(no_args_is_help=True)
console = Console()

IMAGE = "batchstack/sipp:latest"

NETWORK_HELP = (
    "Docker network: 'host' (default; required for SIP to reach external targets, since SIPp "
    "advertises its own IP in Via/Contact), 'bridge', or a named network."
)
TRANSPORT_HELP = "SIPp transport: u1 (UDP), t1 (TCP), l1 (TLS; needs certs via --sipp-arg)"


def _make_executor(**kwargs) -> SIPpDockerExecutor:
    try:
        return SIPpDockerExecutor(docker_image=IMAGE, **kwargs)
    except (FileNotFoundError, ValueError) as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)


def _preflight() -> None:
    err = preflight(IMAGE)
    if err:
        console.print(f"[red]{err}[/red]")
        raise typer.Exit(2)


def _report(title: str, executor: SIPpDockerExecutor, target: str, success: bool) -> None:
    table = Table(title=title)
    for col in ("Target", "Scenario", "Count", "Transport", "Network", "Exit", "Status"):
        table.add_column(col)
    status = "[green]OK[/green]" if success else "[red]FAIL[/red]"
    table.add_row(
        target,
        executor.scenario_path.name,
        str(executor.call_count or "∞"),
        executor.transport.upper(),
        executor.network or "bridge",
        str(executor.returncode),
        status,
    )
    console.print(table)
    if executor.traces_enabled:
        console.print(f"[cyan]Traces:[/cyan] {executor.trace_dir_host}/{executor.trace_prefix}_*")


@app.command()
def docker(
    target: str = typer.Argument(..., help="Target host[:port]"),
    scenario: str = typer.Option("options", help="Bundled scenario name or path to scenario XML"),
    count: int = typer.Option(3, help="How many calls (scenario iterations) to run"),
    rate: int = typer.Option(1, help="Calls per second"),
    transport: str = typer.Option("u1", help=TRANSPORT_HELP),
    local_port: int = typer.Option(5061, help="Local SIP source port"),
    service: Optional[str] = typer.Option(
        None, help="Value for [service] (Request-URI user part), for scenarios that use it"
    ),
    network: str = typer.Option("host", help=NETWORK_HELP),
    trace_dir: str = typer.Option("./captures/sipp_logs", help="Directory to store SIPp traces/logs"),
    sipp_arg: Optional[list[str]] = typer.Option(
        None, "--sipp-arg", help="Extra raw argument passed to SIPp (repeatable)"
    ),
):
    """Run a UAC scenario (default: SIP OPTIONS ping) against TARGET using SIPp in Docker."""
    executor = _make_executor(
        scenario_path=scenario,
        target_ip=target,
        local_port=local_port,
        transport=transport,
        call_count=count,
        call_rate=rate,
        service=service,
        is_uac=True,
        network=network,
        trace_dir_host=trace_dir,
        extra_args=sipp_arg,
    )
    _preflight()
    success = executor.run()
    _report("SIPp UAC Results", executor, target, success)
    if not success:
        raise typer.Exit(1)


@app.command()
def uas(
    scenario: str = typer.Option("uas_options", help="Bundled scenario name or path to scenario XML"),
    count: int = typer.Option(0, help="Exit after N calls (0 = run until Ctrl+C)"),
    transport: str = typer.Option("u1", help=TRANSPORT_HELP),
    local_port: int = typer.Option(5060, help="Port to listen on"),
    network: str = typer.Option("host", help=NETWORK_HELP),
    trace_dir: str = typer.Option("./captures/sipp_logs", help="Directory to store SIPp traces/logs"),
    sipp_arg: Optional[list[str]] = typer.Option(
        None, "--sipp-arg", help="Extra raw argument passed to SIPp (repeatable)"
    ),
):
    """Run a UAS scenario (default: answer OPTIONS with 200 OK) using SIPp in Docker."""
    executor = _make_executor(
        scenario_path=scenario,
        local_port=local_port,
        transport=transport,
        call_count=count or None,
        is_uac=False,
        network=network,
        trace_dir_host=trace_dir,
        extra_args=sipp_arg,
    )
    _preflight()
    success = executor.run()
    _report("SIPp UAS Results", executor, f"listen :{local_port}", success)
    if not success:
        raise typer.Exit(1)


@app.command("scenarios")
def scenarios():
    """List bundled SIPp scenarios."""
    for name in list_bundled_scenarios():
        console.print(name)
