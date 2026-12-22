import json
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import typer
from rich.console import Console
from rich.table import Table

from batchstack.cli.run import STATUS_STYLE, print_summary
from batchstack.junit import to_junit
from batchstack.runner import load_manifest, rebuild_report

app = typer.Typer(no_args_is_help=True, help="Inspect past runs in the runs directory.")
console = Console()

RUNS_DIR_OPT = typer.Option("./runs", "--runs-dir", help="Where run directories live")


def _run_dirs(runs_dir: str) -> List[Path]:
    """Run directories (those holding a manifest.json), newest first."""
    root = Path(runs_dir)
    if not root.is_dir():
        return []
    return sorted((p.parent for p in root.glob("*/manifest.json")), key=lambda p: p.name, reverse=True)


def resolve_run(ref: str, runs_dir: str) -> Path:
    """A run directory path, a run ID (or unique prefix of one), or 'latest'."""
    p = Path(ref)
    if (p / "manifest.json").is_file():
        return p.resolve()
    dirs = _run_dirs(runs_dir)
    if ref == "latest":
        if not dirs:
            raise typer.BadParameter(f"no runs in {runs_dir}")
        return dirs[0].resolve()
    matches = [d for d in dirs if d.name.startswith(ref)]
    if len(matches) == 1:
        return matches[0].resolve()
    if not matches:
        raise typer.BadParameter(f"no run matching '{ref}' in {runs_dir}")
    raise typer.BadParameter(f"'{ref}' matches {len(matches)} runs; use more of the run ID")


def _local_time(iso: Optional[str]) -> str:
    """Manifest times are UTC ISO-8601; show them in local time."""
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return iso or ""


def _load(run_dir: Path) -> dict:
    return {**load_manifest(run_dir), "run_dir": str(run_dir)}


@app.command("list")
def list_runs(
    runs_dir: str = RUNS_DIR_OPT,
    limit: int = typer.Option(20, help="Show at most N runs (newest first); 0 = all"),
):
    """List runs, newest first."""
    dirs = _run_dirs(runs_dir)
    if not dirs:
        console.print(f"No runs in {runs_dir}")
        return
    table = Table(title=f"Runs in {runs_dir}")
    for col in ("Run ID", "Started", "Scenario", "Target", "Status", "Calls", "p95", "Packets"):
        table.add_column(col, justify="right" if col in ("Calls", "p95", "Packets") else "left")
    for d in dirs[:limit or None]:
        try:
            m = load_manifest(d)
        except (OSError, json.JSONDecodeError):
            table.add_row(d.name, "", "", "", "[red]unreadable[/]", "", "", "")
            continue
        sipp = m.get("sipp") or {}
        stats = sipp.get("stats") or {}
        rt = (sipp.get("messages") or {}).get("response_time") or {}
        status = m.get("status", "?")
        table.add_row(
            m.get("run_id", d.name),
            _local_time(m.get("started_at")),
            m["config"]["scenario"],
            m["config"]["target"],
            f"[{STATUS_STYLE.get(status, 'white')}]{status}[/]",
            f"{stats['calls_successful']}/{stats['calls_total']}" if stats else "-",
            f"{rt['p95_ms']:.1f} ms" if rt else "-",
            str((m.get("capture") or {}).get("packets", "-")),
        )
    console.print(table)


@app.command("show")
def show(
    run: str = typer.Argument("latest", help="Run ID (or prefix), run directory, or 'latest'"),
    runs_dir: str = RUNS_DIR_OPT,
    as_json: bool = typer.Option(False, "--json", help="Print the manifest as JSON"),
):
    """Show a run's summary."""
    m = _load(resolve_run(run, runs_dir))
    if as_json:
        print(json.dumps(m, indent=2))
    else:
        print_summary(m)


@app.command("report")
def report(
    run: str = typer.Argument("latest", help="Run ID (or prefix), run directory, or 'latest'"),
    runs_dir: str = RUNS_DIR_OPT,
):
    """Re-analyze a run's capture and regenerate its report.html (e.g. after upgrading batchstack)."""
    run_dir = resolve_run(run, runs_dir)
    m = rebuild_report(run_dir)
    for e in (m.get("analysis") or {}).get("errors", []):
        console.print(f"[yellow]{e}[/yellow]")
    console.print(f"[cyan]Report:[/cyan] {run_dir / 'report.html'}")


@app.command("junit")
def junit(
    runs: Optional[List[str]] = typer.Argument(None, help="Runs to include (default: all in --runs-dir)"),
    out: str = typer.Option(..., "--out", "-o", help="Path to write the JUnit XML"),
    runs_dir: str = RUNS_DIR_OPT,
    fail_on_failure: bool = typer.Option(False, help="Exit 1 if any included run did not pass"),
):
    """Combine runs into one JUnit XML file, e.g. after running several scenarios in CI."""
    dirs = [resolve_run(r, runs_dir) for r in runs] if runs else _run_dirs(runs_dir)
    if not dirs:
        console.print(f"[red]No runs found in {runs_dir}[/red]")
        raise typer.Exit(2)
    manifests = [_load(d) for d in sorted(dirs, key=lambda p: p.name)]
    Path(out).write_text(to_junit(manifests))
    failed = sum(m["status"] != "pass" for m in manifests)
    console.print(f"Wrote {out}: {len(manifests)} runs, {failed} not passing")
    if fail_on_failure and failed:
        raise typer.Exit(1)
