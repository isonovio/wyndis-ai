import unittest
from datetime import UTC, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import msgspec

from wyndis_ai.records.speech import SpeechEntry, join_by_minute

_AT = datetime(2026, 12, 19, 19, 0, 3, tzinfo=UTC)
_LINE = b'{"at":"2026-12-19T19:00:03Z","text":"We lost the pistol round."}\n'
_AMSTERDAM = ZoneInfo("Europe/Amsterdam")


def _said(hour: int, minute: int, second: int, text: str) -> SpeechEntry:
    return SpeechEntry(datetime(2026, 12, 19, hour, minute, second, tzinfo=UTC), text)


class SpeechEntryTests(unittest.TestCase):
    def test_a_line_is_the_time_in_utc_and_the_text_as_json(self) -> None:
        self.assertEqual(SpeechEntry(_AT, "We lost the pistol round.").to_line(), _LINE)

    def test_parsing_a_line_gives_the_entry_back(self) -> None:
        self.assertEqual(SpeechEntry.parse(_LINE), SpeechEntry(_AT, "We lost the pistol round."))

    def test_a_time_with_another_offset_is_the_same_moment(self) -> None:
        amsterdam = datetime(2026, 12, 19, 20, 0, 3, tzinfo=timezone(timedelta(hours=1)))
        self.assertEqual(SpeechEntry.parse(SpeechEntry(amsterdam, "gg").to_line()).at, _AT)

    def test_a_line_that_is_not_an_entry_cannot_be_read(self) -> None:
        unreadable = [b"", b"{", b'{"text":"gg"}', b'{"at":"2026-12-19T19:00:03","text":"gg"}', b'{"at":5,"text":"gg"}']
        for line in unreadable:
            with self.subTest(line=line), self.assertRaises(msgspec.DecodeError):
                SpeechEntry.parse(line)


class JoinByMinuteTests(unittest.TestCase):
    def test_what_was_said_within_a_minute_becomes_one_entry_at_the_start_of_that_minute(self) -> None:
        entries = [
            _said(19, 0, 3, "We lost the pistol round."),
            _said(19, 0, 59, "Save the AK."),
            _said(19, 1, 0, "Nice."),
        ]
        joined = [_said(19, 0, 0, "We lost the pistol round. Save the AK."), _said(19, 1, 0, "Nice.")]
        self.assertEqual(join_by_minute(entries), joined)

    def test_an_entry_stored_after_one_of_the_next_minute_still_joins_its_own_minute(self) -> None:
        entries = [
            _said(19, 0, 50, "One."),
            _said(19, 1, 1, "Three."),
            _said(19, 0, 59, "Two."),
            _said(19, 1, 20, "Four."),
        ]
        self.assertEqual(join_by_minute(entries), [_said(19, 0, 0, "One. Two."), _said(19, 1, 0, "Three. Four.")])

    def test_no_entries_join_to_none(self) -> None:
        self.assertEqual(join_by_minute([]), [])
