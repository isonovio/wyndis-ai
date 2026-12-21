import asyncio
import logging
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from typing import Annotated

import typer

from wyndis_ai.answer.prompt import Prompt, Question
from wyndis_ai.client.claude import Claude, ClaudeError, ClaudeResponse
from wyndis_ai.client.object_storage import ObjectStorageError
from wyndis_ai.client.transcription import TranscriptionError
from wyndis_ai.config import Config, load_config
from wyndis_ai.memory_review import ImportedPush, ReviewPushError
from wyndis_ai.supervisor import channel_prompt_composer, import_review_push, run_service, transcribe_file

app = typer.Typer(add_completion=False)
_FAILURES = (OSError, ValueError, ClaudeError, ObjectStorageError, TranscriptionError, ReviewPushError)


@contextmanager
def _a_failure_ends_the_command() -> Generator[None]:
    try:
        yield
    except _FAILURES as error:
        typer.echo(f"wyndis-ai: {error}", err=True)
        raise typer.Exit(1) from None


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


def _format_claude_response(response: ClaudeResponse) -> str:
    usage = (
        f"model={response.model} stop_reason={response.stop_reason} "
        f"uncached_input={response.uncached_input_tokens} cache_read={response.cache_read_tokens} "
        f"cache_write={response.cache_write_tokens} output={response.output_tokens}"
    )
    return f"=== answer\n{response.text}\n=== usage\n{usage}"


def _send_to_claude(config: Config, prompt: Prompt) -> ClaudeResponse:
    claude = Claude.from_environment(config.claude)
    return asyncio.run(
        claude.send_message(
            system_blocks=prompt.system_blocks,
            cached_user_blocks=prompt.context_blocks,
            uncached_user_block=prompt.question_block,
        )
    )


def _format_imported_push(imported: ImportedPush) -> str:
    lines = [
        *(f"replaced {key}" for key in imported.replaced),
        *(f"created {key}" for key in imported.created),
        *(f"deleted {key}" for key in imported.deleted),
    ]
    return "\n".join(lines) or "nothing to change"


@app.callback()
def main() -> None:
    """Twitch chat bot backend."""


@app.command()
def replay(
    question: Annotated[str, typer.Argument(help="Question to ask")],
    config_path: Annotated[Path, typer.Option("--config", help="Path to the TOML configuration")],
    channel_name: Annotated[str, typer.Option("--channel", help="Channel name from the configuration")],
    at: Annotated[str | None, typer.Option(help="ISO 8601 moment, channel-local; default now")] = None,
    asker: Annotated[str, typer.Option(help="Name shown as the asker")] = "replay",
    send: Annotated[bool, typer.Option("--send", help="Send the prompt to the model and print its answer")] = False,
) -> None:
    """Print the prompt this question would produce at a moment."""
    with _a_failure_ends_the_command():
        config = load_config(config_path)
        channel = config.channel(channel_name)
        asked = Question(asker, question, _parse_moment(at, channel.zone_info))
        prompt = channel_prompt_composer(config, channel).compose(asked)
        typer.echo(_format_prompt(prompt))
        if send:
            typer.echo(_format_claude_response(_send_to_claude(config, prompt)))


@app.command()
def run(config_path: Annotated[Path, typer.Option("--config", help="Path to the TOML configuration")]) -> None:
    """Capture chat and speech, consolidate and back up both, and answer questions until stopped."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    with _a_failure_ends_the_command():
        asyncio.run(run_service(load_config(config_path)))


@app.command()
def import_memory(
    folder: Annotated[Path, typer.Argument(help="Folder of a review push: fingerprints.json and files/")],
    config_path: Annotated[Path, typer.Option("--config", help="Path to the TOML configuration")],
) -> None:
    """Make a review's edits to the digests and notes, unless one of those files changed since the pull."""
    with _a_failure_ends_the_command():
        typer.echo(_format_imported_push(asyncio.run(import_review_push(load_config(config_path), folder))))


@app.command()
def transcribe(audio_file: Annotated[Path, typer.Argument(help="Audio file to transcribe")]) -> None:
    """Print what the transcription provider hears in an audio file, one utterance a line."""
    with _a_failure_ends_the_command():
        utterances = asyncio.run(transcribe_file(audio_file))
        for utterance in utterances:
            typer.echo(f"{utterance.start_seconds:7.2f} {utterance.text}")
        if not utterances:
            typer.echo("wyndis-ai: no speech found", err=True)
