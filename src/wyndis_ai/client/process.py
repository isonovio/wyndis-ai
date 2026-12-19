import asyncio
import signal
from asyncio.subprocess import Process
from contextlib import suppress

_SECONDS_TO_EXIT_AFTER_INTERRUPT = 10


async def run_child_process(*command: str) -> int:
    process = await asyncio.create_subprocess_exec(*command, start_new_session=True)
    try:
        return await process.wait()
    finally:
        await _interrupt_and_wait(process)


async def _interrupt_and_wait(process: Process) -> None:
    if process.returncode is not None:
        return
    with suppress(ProcessLookupError):
        process.send_signal(signal.SIGINT)
        try:
            await asyncio.wait_for(process.wait(), _SECONDS_TO_EXIT_AFTER_INTERRUPT)
        except TimeoutError:
            process.kill()
    await process.wait()
