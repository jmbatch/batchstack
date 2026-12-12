# main.py
import typer
from batchstack.cli.logtest import app as logtest_app
from batchstack.cli.pingcheck import app as pingcheck_app
from batchstack.cli.sipcheck import app as sipcheck_app
from batchstack.cli.capture import app as capture_app
from batchstack.cli.run import run as run_command

app = typer.Typer(no_args_is_help=True)
app.command("run")(run_command)
app.add_typer(logtest_app, name="logtest")
app.add_typer(pingcheck_app, name="pingcheck")
app.add_typer(sipcheck_app, name="sipcheck")
app.add_typer(capture_app, name="capture")

if __name__ == "__main__":
    app()
