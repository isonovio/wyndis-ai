import unittest
from datetime import UTC, datetime, timedelta, timezone

import msgspec

from wyndis_ai.speech.entries import SpeechEntry

_AT = datetime(2026, 12, 19, 19, 0, 3, tzinfo=UTC)
_LINE = b'{"at":"2026-12-19T19:00:03Z","text":"We lost the pistol round."}\n'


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
