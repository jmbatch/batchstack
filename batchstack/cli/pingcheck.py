import typer
from rich.console import Console
from rich.table import Table
from batchstack.networktools import PingExecutor

app = typer.Typer()
console = Console()

@app.command()
def ping(
    target: str = typer.Argument(..., help="Host, CIDR, or comma-separated list"),
    count: int = typer.Option(3, help="Ping count per host"),
):
    """Ping one host, a comma-separated list, or every host in a CIDR. Exits 1 if any host is unreachable."""
    executor = PingExecutor(targets=target, count=count)
    results = executor.run()

    table = Table(title="Ping Results")
    table.add_column("Host", style="cyan")
    table.add_column("Success", justify="right", style="magenta")
    table.add_column("Pct", justify="right", style="green")
    table.add_column("Min", justify="right")
    table.add_column("Avg", justify="right")
    table.add_column("Max", justify="right")
    table.add_column("Status", style="bold")

    for result in results:
        min_rtt = f"{result['min']:.1f}ms" if result["min"] else "-"
        avg_rtt = f"{result['avg']:.1f}ms" if result["avg"] else "-"
        max_rtt = f"{result['max']:.1f}ms" if result["max"] else "-"
        success_ratio = f"{result['received']}/{result['sent']}" if result['sent'] else "0/0"
        status = "[green]OK[/green]" if result["pct"] > 0 else "[red]FAIL[/red]"

        table.add_row(
            result["host"], success_ratio, f"{result['pct']:.0f}%",
            min_rtt, avg_rtt, max_rtt, status
        )

    console.print(table)
    if any(r["pct"] == 0 for r in results):
        raise typer.Exit(1)
