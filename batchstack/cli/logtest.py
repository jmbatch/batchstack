import typer
from batchstack.logger import setup_logger

app = typer.Typer()

@app.command()
def log(
    level: str = typer.Option("info", help="Logging level: debug/info/warning/error")
):
    """Test the batchstack logger output."""
    level_map = {
        "debug": 10,
        "info": 20,
        "warning": 30,
        "error": 40
    }

    log = setup_logger(level=level_map.get(level.lower(), 20))
    log.debug("This is a DEBUG message")
    log.info("This is an INFO message")
    log.warning("This is a WARNING message")
    log.error("This is an ERROR message")
