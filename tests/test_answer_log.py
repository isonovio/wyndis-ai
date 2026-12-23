import json
import tempfile
import unittest
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import msgspec

from chat_samples import VIEWER9
from folders import folder_at
from wyndis_ai.answer.log import AnswerLog, AnswerRecord, ModelResponse


def _record(asked_at: datetime, error: str | None = None) -> AnswerRecord:
    response = ModelResponse("They are on Mirage.", "claude-opus-5-5", "end_turn", 40, 900, 0, 25)
    return AnswerRecord(asked_at, "alice", VIEWER9, "what map?", response, "They are on Mirage.", error)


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

    def test_a_line_spells_out_the_asker_the_question_the_response_and_what_was_posted(self) -> None:
        self.log.append(_record(datetime(2026, 12, 19, 21, 10, tzinfo=UTC)))
        expected = {
            "asked_at": "2026-12-19T21:10:00Z",
            "channel": "alice",
            "asker": {"id": "200000009", "name": "viewer9", "display_name": "Viewer9"},
            "question": "what map?",
            "response": {
                "text": "They are on Mirage.",
                "model": "claude-opus-5-5",
                "stop_reason": "end_turn",
                "uncached_input_tokens": 40,
                "cache_read_tokens": 900,
                "cache_write_tokens": 0,
                "output_tokens": 25,
            },
            "chat_message": "They are on Mirage.",
            "error": None,
        }
        self.assertEqual(json.loads((self.log.root / "2026-12-19.jsonl").read_bytes()), expected)

    def test_counts_answers_by_utc_day_whatever_the_timezone_of_the_record(self) -> None:
        one_hour_ahead = timezone(timedelta(hours=1))
        self.log.append(_record(datetime(2026, 12, 19, 23, 30, tzinfo=UTC)))
        self.log.append(_record(datetime(2026, 12, 20, 0, 30, tzinfo=one_hour_ahead), error="overloaded"))
        self.log.append(_record(datetime(2026, 12, 20, 9, 0, tzinfo=UTC)))
        self.assertEqual(self.log.count_on(date(2026, 12, 19)), 2)
        self.assertEqual(self.log.count_on(date(2026, 12, 20)), 1)

    def test_finished_files_are_the_utc_days_that_had_ended_by_the_moment(self) -> None:
        self.assertEqual(self.log.finished_files(datetime(2026, 12, 21, tzinfo=UTC)), [])
        for day in (20, 18, 19):
            self.log.append(_record(datetime(2026, 12, day, 21, 10, tzinfo=UTC)))
        ended = [self.log.root / "2026-12-18.jsonl", self.log.root / "2026-12-19.jsonl"]
        self.assertEqual(self.log.finished_files(datetime(2026, 12, 20, 23, 59, tzinfo=UTC)), ended)
        one_hour_ahead = timezone(timedelta(hours=1))
        self.assertEqual(self.log.finished_files(datetime(2026, 12, 20, 0, 30, tzinfo=one_hour_ahead)), ended[:1])
