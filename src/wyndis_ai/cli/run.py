import asyncio
import logging
from pathlib import Path
from typing import Annotated

import typer

from wyndis_ai.cli.failures import a_failure_ends_the_command
from wyndis_ai.client.claude import ClaudeError
from wyndis_ai.client.object_storage import ObjectStorageError
from wyndis_ai.config import load_config
from wyndis_ai.supervisor import run_service


def _configure_logging() -> None:
    """Libraries log from WARNING up, since at INFO they print addresses that carry keys."""
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("wyndis_ai").setLevel(logging.INFO)


def run(config_path: Annotated[Path, typer.Option("--config", help="Path to the TOML configuration")]) -> None:
    """Capture chat and speech, consolidate and back up both, and answer questions until stopped."""
    _configure_logging()
    with a_failure_ends_the_command(OSError, ValueError, ClaudeError, ObjectStorageError):
        asyncio.run(run_service(load_config(config_path)))
