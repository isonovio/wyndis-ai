import asyncio
import fcntl
import tempfile
import unittest
from pathlib import Path

from wyndis_ai.memory_lock import MemoryLock


class MemoryLockTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.file = Path(temp.name) / "data" / ".memory.lock"
        self.lock = MemoryLock(self.file)

    def another_process_could_lock(self) -> bool:
        """A lock taken through a file opened anew conflicts as another process's would."""
        with self.file.open("a") as handle:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            return True

    async def hold(self, events: list[str], name: str, seconds: float) -> None:
        async with self.lock.held():
            events.append(f"{name} holds")
            await asyncio.sleep(seconds)
            events.append(f"{name} lets go")

    async def test_another_process_cannot_take_it_while_it_is_held_and_can_after(self) -> None:
        async with self.lock.held():
            self.assertFalse(self.another_process_could_lock())
        self.assertTrue(self.another_process_could_lock())

    async def test_a_second_holder_waits_until_the_first_lets_go(self) -> None:
        events: list[str] = []
        first = asyncio.create_task(self.hold(events, "first", 0.3))
        await asyncio.sleep(0.05)
        await asyncio.gather(first, self.hold(events, "second", 0))
        self.assertEqual(events, ["first holds", "first lets go", "second holds", "second lets go"])

    async def test_a_holder_cancelled_while_waiting_leaves_it_free(self) -> None:
        events: list[str] = []
        async with self.lock.held():
            waiting = asyncio.create_task(self.hold(events, "waiting", 0))
            await asyncio.sleep(0.15)
            waiting.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await waiting
        self.assertEqual(events, [])
        self.assertTrue(self.another_process_could_lock())
