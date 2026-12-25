import asyncio
import logging
from pathlib import Path

from wyndis_ai.assembly.clients import open_clients
from wyndis_ai.cli.failures import a_failure_ends_the_command
from wyndis_ai.cli.options import ConfigFile
from wyndis_ai.client.claude import ClaudeError
from wyndis_ai.client.object_storage import ObjectStorageError
from wyndis_ai.supervisor import load_or_restore_config, run_service


def _configure_logging() -> None:
    """Libraries log from WARNING up, since at INFO they print addresses that carry keys."""
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("wyndis_ai").setLevel(logging.INFO)


def run(config_file: ConfigFile) -> None:
    """Capture chat and speech, consolidate and back up both, and answer questions until stopped."""
    _configure_logging()
    with a_failure_ends_the_command(OSError, ValueError, ClaudeError, ObjectStorageError):
        asyncio.run(_run(config_file))


async def _run(config_file: Path) -> None:
    async with open_clients() as clients:
        await run_service(await load_or_restore_config(config_file, clients), clients)
