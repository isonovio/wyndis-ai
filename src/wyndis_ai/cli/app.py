import typer

from wyndis_ai.cli.changes import write_changes_between
from wyndis_ai.cli.check import check
from wyndis_ai.cli.merge import merge_changes
from wyndis_ai.cli.replay import replay
from wyndis_ai.cli.run import run
from wyndis_ai.cli.transcribe import transcribe

app = typer.Typer(add_completion=False)


@app.callback()
def main() -> None:
    """Twitch chat bot backend."""


app.command()(replay)
app.command()(run)
app.command()(check)
app.command(name="changes")(write_changes_between)
app.command(name="merge")(merge_changes)
app.command()(transcribe)
