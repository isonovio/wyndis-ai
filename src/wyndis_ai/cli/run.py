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


def run(config_path: Annotated[Path, typer.Option("--config", help="Path to the TOML configuration")]) -> None:
    """Capture chat and speech, consolidate and back up both, and answer questions until stopped."""
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    with a_failure_ends_the_command(OSError, ValueError, ClaudeError, ObjectStorageError):
        asyncio.run(run_service(load_config(config_path)))
