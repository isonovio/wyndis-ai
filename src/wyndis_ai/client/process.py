import asyncio
import signal
from asyncio import StreamReader
from asyncio.subprocess import PIPE, Process
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

_SECONDS_TO_EXIT_AFTER_INTERRUPT = 10


async def run_child_process(*command: str) -> int:
    async with _child_process(*command) as process:
        return await process.wait()


async def read_child_process_output(*command: str) -> bytes:
    async with _child_process(*command, stdout=PIPE) as process:
        output, _ = await process.communicate()
        return output


@asynccontextmanager
async def child_process_output(*command: str) -> AsyncGenerator[StreamReader]:
    async with _child_process(*command, stdout=PIPE) as process:
        assert process.stdout
        yield process.stdout


@asynccontextmanager
async def _child_process(*command: str, stdout: int | None = None) -> AsyncGenerator[Process]:
    process = await asyncio.create_subprocess_exec(*command, stdout=stdout, start_new_session=True)
    try:
        yield process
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
