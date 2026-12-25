import asyncio
import logging
import signal
from pathlib import Path

from wyndis_ai.assembly.clients import Clients
from wyndis_ai.assembly.job import Job
from wyndis_ai.assembly.service import assemble
from wyndis_ai.assembly.state import backup_service
from wyndis_ai.config import Config, load_config, state_of
from wyndis_ai.state.backup.config import BackupConfig

_LOG = logging.getLogger(__name__)


async def load_or_restore_config(config_file: Path, clients: Clients) -> Config:
    """Loads the configuration. A disk that lacks it, or a file it names, gets the state back from the backup first."""
    try:
        return load_config(config_file)
    except FileNotFoundError as error:
        _LOG.warning("restoring the state from the backup before the start: %s", error)
    backup = backup_service(state_of(config_file), BackupConfig(), clients.object_storage)
    await backup.restore_missing_files()
    return load_config(config_file)


async def run_service(config: Config, clients: Clients) -> None:
    """Runs every job of the service until a stop signal, with the backup's restore before them, its uploads
    among them and its last upload after."""
    async with assemble(config, clients) as service:
        match service.backup:
            case None:
                await _run_until_a_stop_signal(service.jobs)
            case backup:
                await backup.restore_missing_files()
                await _run_until_a_stop_signal([*service.jobs, backup.keep_uploading])
                await backup.upload_changed_files()


async def _run_until_a_stop_signal(jobs: list[Job]) -> None:
    stop_requested = asyncio.Event()
    for stop_signal in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(stop_signal, stop_requested.set)
    async with asyncio.TaskGroup() as tasks:
        running = [tasks.create_task(job()) for job in jobs]
        _LOG.info("started %s jobs", len(jobs))
        await stop_requested.wait()
        for task in running:
            task.cancel()
