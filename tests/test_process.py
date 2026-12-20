import asyncio
import sys
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from wyndis_ai.client.process import child_process_output, read_child_process_output, run_child_process

_APPEND_UNTIL_INTERRUPTED = """
import sys, time
try:
    while True:
        with open(sys.argv[1], "a") as output:
            output.write("line\\n")
        time.sleep(0.01)
except KeyboardInterrupt:
    pass
"""
_PRINT_UNTIL_INTERRUPTED = """
import time
try:
    while True:
        print("line", flush=True)
        time.sleep(0.01)
except KeyboardInterrupt:
    pass
"""
_APPEND_AND_IGNORE_INTERRUPTS = """
import signal, sys, time
signal.signal(signal.SIGINT, signal.SIG_IGN)
while True:
    with open(sys.argv[1], "a") as output:
        output.write("line\\n")
    time.sleep(0.01)
"""


async def _until(condition: Callable[[], bool]) -> None:
    async with asyncio.timeout(10):
        while not condition():
            await asyncio.sleep(0.01)


class RunChildProcessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.output = Path(temp.name) / "output"
        self.output.touch()

    def line_count(self) -> int:
        return len(self.output.read_bytes().splitlines())

    async def assert_cancelling_ends(self, source: str) -> None:
        task = asyncio.create_task(run_child_process(sys.executable, "-c", source, str(self.output)))
        await _until(lambda: self.line_count() > 0)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        lines_when_cancelled = self.line_count()
        await asyncio.sleep(0.1)
        self.assertEqual(self.line_count(), lines_when_cancelled)

    async def test_returns_the_exit_code(self) -> None:
        self.assertEqual(await run_child_process(sys.executable, "-c", "import sys; sys.exit(3)"), 3)

    async def test_cancelling_interrupts_the_child(self) -> None:
        await self.assert_cancelling_ends(_APPEND_UNTIL_INTERRUPTED)

    async def test_cancelling_kills_a_child_that_ignores_the_interrupt(self) -> None:
        with patch("wyndis_ai.client.process._SECONDS_TO_EXIT_AFTER_INTERRUPT", 0.1):
            await self.assert_cancelling_ends(_APPEND_AND_IGNORE_INTERRUPTS)


class ReadChildProcessOutputTests(unittest.IsolatedAsyncioTestCase):
    async def test_returns_what_the_child_printed_even_when_it_fails(self) -> None:
        source = "import sys; print('printed'); sys.exit(1)"
        self.assertEqual(await read_child_process_output(sys.executable, "-c", source), b"printed\n")


class ChildProcessOutputTests(unittest.IsolatedAsyncioTestCase):
    async def test_gives_the_output_while_the_child_runs_and_interrupts_the_child_on_leaving(self) -> None:
        async with child_process_output(sys.executable, "-c", _PRINT_UNTIL_INTERRUPTED) as output:
            self.assertEqual(await output.readline(), b"line\n")
        async with asyncio.timeout(10):
            rest_until_the_child_exited = await output.read()
        self.assertTrue(output.at_eof())
        self.assertEqual(rest_until_the_child_exited.replace(b"line\n", b""), b"")
