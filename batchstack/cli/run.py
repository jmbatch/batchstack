import json
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from batchstack.junit import to_junit
from batchstack.networktools.docker_utils import preflight
from batchstack.runner import CAPTURE_IMAGE, SIPP_IMAGE, RunConfig, TestRun

console = Console()

STATUS_STYLE = {"pass": "green", "fail": "red", "error": "red", "interrupted": "yellow"}
EXIT_CODES = {"pass": 0, "fail": 1, "error": 2, "interrupted": 130}


def _fmt_counts(d: Optional[dict]) -> str:
    return ", ".join(f"{k} ×{v}" for k, v in sorted((d or {}).items())) or "-"


def print_summary(m: dict) -> None:
    status = m["status"]
    table = Table(title=f"Run {m['run_id']}", show_header=False, title_justify="left")
    table.add_column(style="bold cyan")
    table.add_column()

    table.add_row("Status", f"[{STATUS_STYLE.get(status, 'white')}]{status.upper()}[/]")
    table.add_row("Scenario", f"{m['scenario']['copy']} (from {m['scenario']['source']})")
    table.add_row("Target", f"{m['config']['target']}  transport={m['config']['transport']}  network={m['config']['network']}")
    table.add_row("Duration", f"{m['duration_s']}s")

    sipp = m.get("sipp") or {}
    if "exit_code" in sipp:
        table.add_row("SIPp exit", f"{sipp['exit_code']} ({sipp['exit_meaning']})")
    stats = sipp.get("stats")
    if stats:
        calls = f"{stats['calls_successful']}/{stats['calls_total']} successful"
        if stats["calls_failed"]:
            calls += f", [red]{stats['calls_failed']} failed[/]"
        table.add_row("Calls", calls)
        if stats["failure_reasons"]:
            table.add_row("Failures", _fmt_counts(stats["failure_reasons"]))
        if stats["retransmissions"]:
            table.add_row("Retransmissions", str(stats["retransmissions"]))
    msgs = sipp.get("messages")
    if msgs:
        table.add_row("Responses recv", _fmt_counts(msgs["responses"]["received"]))
        if msgs["responses"]["sent"]:
            table.add_row("Responses sent", _fmt_counts(msgs["responses"]["sent"]))
        rt = msgs.get("response_time")
        if rt:
            table.add_row(
                "Response time",
                f"min {rt['min_ms']:.1f} / avg {rt['avg_ms']:.1f} / p95 {rt['p95_ms']:.1f} / max {rt['max_ms']:.1f} ms",
            )
        if msgs["unanswered_transactions"]:
            table.add_row("Unanswered", f"[red]{msgs['unanswered_transactions']} transactions[/]")

    rtp = (m.get("analysis") or {}).get("rtp_streams")
    for s in rtp or []:
        bad = s["problem"] or (s["lost_pct"] or 0) > 1
        line = (f"{s['src']} → {s['dst']} {s['payload']}: {s['packets']} pkts, "
                f"lost {s['lost_pct']}%, jitter mean {s['jitter_ms']['mean']} / max {s['jitter_ms']['max']} ms")
        table.add_row("RTP", f"[red]{line}[/]" if bad else line)

    cap = m.get("capture")
    if cap:
        pk = cap.get("packets")
        if pk is not None:
            detail = f"{cap['file']} ({pk} packets, filter: {cap['filter']})"
        else:
            detail = f"nothing recorded (filter: {cap['filter']})"
        table.add_row("Capture", detail)

    for w in m["warnings"]:
        table.add_row("Warning", f"[yellow]{w}[/]")
    for e in m["errors"]:
        table.add_row("Error", f"[red]{e}[/]")
    console.print(table)
    console.print(f"[cyan]Run directory:[/cyan] {m['run_dir']}")
    if m.get("report"):
        console.print(f"[cyan]Report:[/cyan] {m['run_dir']}/{m['report']}")


def run(
    scenario: str = typer.Argument(..., help="Bundled scenario name (see `sipcheck scenarios`) or path to XML"),
    target: str = typer.Argument(..., help="Target host[:port]"),
    count: int = typer.Option(1, help="How many calls (scenario iterations)"),
    rate: int = typer.Option(1, help="Calls per second"),
    transport: str = typer.Option("u1", help="SIPp transport: u1 (UDP), t1 (TCP), l1 (TLS)"),
    local_port: int = typer.Option(5061, help="Local SIP source port"),
    service: Optional[str] = typer.Option(None, help="Value for [service] (Request-URI user part)"),
    network: str = typer.Option("host", help="Docker network for SIPp: host, bridge, or a named network"),
    capture: bool = typer.Option(True, "--capture/--no-capture", help="Record a pcapng of the run"),
    iface: str = typer.Option("any", help="Capture interface"),
    capture_filter: Optional[str] = typer.Option(
        None, "--filter", "-f", help="BPF filter (default: host <target IP>, which includes RTP)"
    ),
    capture_drain: float = typer.Option(
        2.0, help="Seconds to keep capturing after SIPp exits (late replies, retransmissions)"
    ),
    runs_dir: str = typer.Option("./runs", help="Where run directories are created"),
    sipp_arg: Optional[list[str]] = typer.Option(None, "--sipp-arg", help="Extra raw SIPp argument (repeatable)"),
    report: bool = typer.Option(True, "--report/--no-report", help="Analyze the capture and write report.html"),
    junit: Optional[str] = typer.Option(None, "--junit", help="Also write a JUnit XML result to this path"),
    as_json: bool = typer.Option(False, "--json", help="Print the manifest as JSON instead of a table"),
):
    """
    Run a scenario end to end: start a capture, run SIPp, stop the capture, and collect
    traces, stats, and a manifest into one run directory. Exit code: 0 pass, 1 fail, 2 error.
    """
    for image in (SIPP_IMAGE,) + ((CAPTURE_IMAGE,) if capture else ()):
        err = preflight(image)
        if err:
            console.print(f"[red]{err}[/red]")
            raise typer.Exit(2)

    cfg = RunConfig(
        scenario=scenario, target=target, count=count, rate=rate, transport=transport,
        local_port=local_port, service=service, network=network, capture=capture, iface=iface,
        capture_filter=capture_filter, capture_drain=capture_drain, report=report, runs_dir=runs_dir, sipp_args=sipp_arg or [],
    )
    try:
        test_run = TestRun(cfg)
    except (FileNotFoundError, ValueError) as e:
        console.print(f"[red]{e}[/red]")
        raise typer.Exit(2)

    if as_json:
        manifest = test_run.execute()
    else:
        with console.status(f"Running {test_run.scenario_path.name} against {target}…"):
            manifest = test_run.execute()

    manifest = {**manifest, "run_dir": str(test_run.run_dir)}
    if junit:
        with open(junit, "w") as f:
            f.write(to_junit([manifest]))
    if as_json:
        print(json.dumps(manifest, indent=2))
    else:
        print_summary(manifest)
    raise typer.Exit(EXIT_CODES.get(manifest["status"], 2))
