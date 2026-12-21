import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import msgspec

from folders import folder_at
from wyndis_ai.answer.log import AnswerLog, AnswerRecord
from wyndis_ai.client.claude import ClaudeResponse


def _record(asked_at: datetime, error: str | None = None) -> AnswerRecord:
    response = ClaudeResponse("They are on Mirage.", "claude-opus-5-5", "end_turn", 40, 900, 0, 25)
    return AnswerRecord(asked_at, "alice", "Viewer9", "what map?", response, "They are on Mirage.", error)


class AnswerLogTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.log = AnswerLog(folder_at(Path(temp.name) / "answers"))

    def test_a_day_without_answers_counts_zero(self) -> None:
        self.assertEqual(self.log.count_on(date(2026, 12, 19)), 0)

    def test_appends_one_json_line_per_record_to_the_file_of_its_utc_day(self) -> None:
        first, second = (
            _record(datetime(2026, 12, 19, 21, 10, tzinfo=UTC)),
            _record(datetime(2026, 12, 19, 23, 59, tzinfo=UTC)),
        )
        self.log.append(first)
        self.log.append(second)
        lines = (self.log.root / "2026-12-19.jsonl").read_bytes().splitlines()
        self.assertEqual([msgspec.json.decode(line, type=AnswerRecord) for line in lines], [first, second])

    def test_counts_answers_by_utc_day_whatever_the_timezone_of_the_record(self) -> None:
        one_hour_ahead = timezone(timedelta(hours=1))
        self.log.append(_record(datetime(2026, 12, 19, 23, 30, tzinfo=UTC)))
        self.log.append(_record(datetime(2026, 12, 20, 0, 30, tzinfo=one_hour_ahead), error="overloaded"))
        self.log.append(_record(datetime(2026, 12, 20, 9, 0, tzinfo=UTC)))
        self.assertEqual(self.log.count_on(date(2026, 12, 19)), 2)
        self.assertEqual(self.log.count_on(date(2026, 12, 20)), 1)
