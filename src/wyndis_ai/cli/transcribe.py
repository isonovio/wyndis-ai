import asyncio
from pathlib import Path
from typing import Annotated

import typer

from wyndis_ai.assembly.speech import transcriber
from wyndis_ai.cli.failures import a_failure_ends_the_command
from wyndis_ai.client.transcription import TranscriptionError, Utterance


def transcribe(audio_file: Annotated[Path, typer.Argument(help="Audio file to transcribe")]) -> None:
    """Print what the transcription provider hears in an audio file, one utterance a line."""
    with a_failure_ends_the_command(OSError, ValueError, TranscriptionError):
        utterances = asyncio.run(_transcribe(audio_file))
        for utterance in utterances:
            typer.echo(f"{utterance.start_seconds:7.2f} {utterance.text}")
        if not utterances:
            typer.echo("wyndis-ai: no speech found", err=True)


async def _transcribe(audio_file: Path) -> list[Utterance]:
    async with transcriber() as speech_transcriber:
        return await speech_transcriber.transcribe(audio_file)
