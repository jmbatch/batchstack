import typer
from rich.console import Console
from rich.table import Table
from batchstack.networktools import SIPpDockerExecutor

app = typer.Typer()
console = Console()

@app.command()
def docker(
    target: str = typer.Argument(...),
    scenario: str = typer.Option("/sipp_scenarios/options.xml", help="Path to scenario XML"),
    count: int = typer.Option(3, help="How many OPTIONS (or calls) to send"),
    transport: str = typer.Option("u1", help="SIPp transport: u1 (UDP), t1 (TCP), l1 (TLS)"),
    local_port: int = typer.Option(5061, help="Local SIP source port"),
    caller: str = typer.Option("1000", help="Caller number (From user)"),
    host_network: bool = typer.Option(False, "--host-network/--no-host-network",
                                      help="Use Docker host networking (Linux only; best for SIP reachability)"),
    trace_dir: str = typer.Option("./captures/sipp_logs", help="Directory to store SIPp traces/logs"),
):
    """Send SIP OPTIONS using SIPp via Docker."""
    executor = SIPpDockerExecutor(
        scenario_path=scenario,
        target_ip=target,
        local_port=local_port,
        transport=transport,
        call_count=count,
        caller_number=caller,
        docker_image="batchstack/sipp:latest",
        is_uac=True,
        use_host_network=host_network,
        trace_dir_host=trace_dir,
        enable_traces=True,
    )

    success = executor.run()

    table = Table(title="SIPp Docker Results")
    table.add_column("Target")
    table.add_column("Scenario")
    table.add_column("Count")
    table.add_column("Transport")
    table.add_column("Host Net")
    table.add_column("Status")

    status = "[green]OK[/green]" if success else "[red]FAIL[/red]"
    table.add_row(target, scenario, str(count), transport.upper(), str(host_network), status)
    console.print(table)
