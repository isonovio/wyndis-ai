from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Annotated

import typer

from wyndis_ai.channel_prompt import compose_channel_prompt
from wyndis_ai.config import load_config
from wyndis_ai.prompt import Prompt, Question

app = typer.Typer(add_completion=False)


def _parse_moment(text: str | None, timezone_without_offset: tzinfo) -> datetime:
    if text is None:
        return datetime.now(UTC)
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone_without_offset)


def _format_blocks(title: str, blocks: list[str]) -> list[str]:
    return [f"=== {title} {number}/{len(blocks)}\n{block}" for number, block in enumerate(blocks, 1)]


def _format_prompt(prompt: Prompt) -> str:
    system = _format_blocks("system", prompt.system_blocks)
    context = _format_blocks("context", prompt.context_blocks)
    return "\n".join([*system, *context, f"=== question\n{prompt.question_block}"])


@app.callback()
def main() -> None:
    """Twitch chat bot backend."""


@app.command()
def replay(
    question: Annotated[str, typer.Argument(help="Question to ask")],
    config_path: Annotated[Path, typer.Option("--config", help="Path to the TOML configuration")],
    channel_name: Annotated[str, typer.Option("--channel", help="Channel name from the configuration")],
    at: Annotated[
        str | None, typer.Option(help="ISO 8601 moment, channel-local without an offset; default now")
    ] = None,
    asker: Annotated[str, typer.Option(help="Name shown as the asker")] = "replay",
) -> None:
    """Print the prompt this question would produce at a moment."""
    try:
        config = load_config(config_path)
        channel = config.channel(channel_name)
        asked = Question(asker, question, _parse_moment(at, channel.zone_info))
        typer.echo(_format_prompt(compose_channel_prompt(config, channel, [], asked)))
    except (OSError, ValueError) as error:
        typer.echo(f"wyndis-ai: {error}", err=True)
        raise typer.Exit(1) from None
