import asyncio
import tempfile
import unittest
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from wyndis_ai.state.folder import Folder, State
from wyndis_ai.state.retention.service import RetentionService

_LOGGER = "wyndis_ai.state.retention.service"
_NOW = datetime(2026, 12, 23, 12, tzinfo=UTC)


@dataclass(frozen=True)
class _Diary:
    """An owner whose files are named by the day they were finished."""

    folder: Folder

    def write(self, day: str) -> Path:
        file = self.folder.file(day)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(day, "utf-8")
        return file

    def finished_files(self, moment: datetime) -> list[Path]:
        return sorted(file for file in self.folder.root.glob("*") if file.name <= f"{moment.date()}")


class RetentionServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = State(Path(temp.name) / "state")
        self.alice, self.bob = _Diary(self.state.folder("diary/alice")), _Diary(self.state.folder("diary/bob"))
        self.service = RetentionService(self.state, [self.alice, self.bob], timedelta(days=30))

    def test_deletes_what_every_owner_finished_longer_ago_than_the_time_to_keep(self) -> None:
        for diary in (self.alice, self.bob):
            diary.write("2026-11-23")
            diary.write("2026-11-24")
        self.service.delete_old_files(_NOW)
        self.assertEqual(self.state.paths(), ["diary/alice/2026-11-24", "diary/bob/2026-11-24"])

    def test_records_each_deletion_so_that_the_backup_follows_it(self) -> None:
        self.alice.write("2026-11-23")
        self.service.delete_old_files(_NOW)
        self.assertEqual(self.state.deleted_paths(), ["diary/alice/2026-11-23"])

    def test_logs_each_deleted_file(self) -> None:
        file = self.alice.write("2026-11-23")
        with self.assertLogs(_LOGGER, "INFO") as logs:
            self.service.delete_old_files(_NOW)
        self.assertEqual([record.args for record in logs.records], [(file,)])

    async def test_deletes_at_the_start_and_again_after_each_wait(self) -> None:
        self.alice.write("2026-01-01")
        with patch("wyndis_ai.state.retention.service._SECONDS_BETWEEN_PASSES", 0.01):
            job = asyncio.create_task(self.service.keep_deleting())
            await asyncio.sleep(0)
            self.assertEqual(self.state.paths(), [])
            self.bob.write("2026-01-02")
            async with asyncio.timeout(10):
                while self.state.paths():
                    await asyncio.sleep(0.01)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
