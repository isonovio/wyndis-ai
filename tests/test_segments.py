import tempfile
import unittest
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import msgspec

from wyndis_ai.records import Author, ChatMessage
from wyndis_ai.segments import Segment, Segments

_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_START = datetime(2026, 12, 19, 19, tzinfo=UTC)
_ROOM_STATE = b'{"message_type": "room_state", "channel_id": "100000001"}\n'


def _minute(count: int) -> datetime:
    return _START + timedelta(minutes=count)


def _message(minute: int, text: str) -> ChatMessage:
    return ChatMessage((_minute(minute) - _EPOCH) // timedelta(microseconds=1), Author("Viewer1"), text)


def _line(message: ChatMessage) -> bytes:
    return msgspec.json.encode({"message_type": "text_message", **msgspec.to_builtins(message)}) + b"\n"


class SegmentsTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(Path(temp.name) / "channel")

    def write(self, minute: int, *messages: ChatMessage, digest: str | None = None) -> Segment:
        segment = self.segments.start_segment(_minute(minute))
        segment.chat.write_bytes(b"".join(_line(message) for message in messages))
        if digest is not None:
            segment.digest_file.write_text(digest, "utf-8")
        return segment

    def test_missing_directory_has_nothing(self) -> None:
        self.assertEqual(self.segments.before(_START), [])
        self.assertEqual(self.segments.live_chat_messages(_START), [])
        self.assertEqual(self.segments.chat_digests(_START), [])

    def test_start_segment_names_the_file_by_its_utc_start(self) -> None:
        amsterdam = datetime(2026, 12, 19, 20, tzinfo=timezone(timedelta(hours=1)))
        segment = self.segments.start_segment(amsterdam)
        self.assertEqual(segment.chat.name, "20261219T190000Z.jsonl")
        self.assertEqual(segment.digest_file.name, "20261219T190000Z.md")
        with self.assertRaises(FileExistsError):
            self.segments.start_segment(_START)

    def test_before_lists_segments_started_at_or_before_the_moment_oldest_first(self) -> None:
        third, first, second = self.write(120), self.write(0), self.write(60)
        self.assertEqual(self.segments.before(_minute(90)), [first, second])
        self.assertEqual(self.segments.before(_minute(120)), [first, second, third])

    def test_chat_messages_stop_at_the_moment_and_skip_other_line_types(self) -> None:
        early, late = _message(1, "early"), _message(3, "late")
        segment = self.write(0)
        segment.chat.write_bytes(_ROOM_STATE + _line(early) + _line(late))
        self.assertEqual(segment.chat_messages(_minute(2)), [early])
        self.assertEqual(segment.chat_messages(_minute(3)), [early, late])

    def test_chat_messages_ignore_a_line_still_being_written(self) -> None:
        done = _message(1, "done")
        segment = self.write(0)
        segment.chat.write_bytes(_line(done) + _line(_message(2, "partial")).rstrip(b"\n"))
        self.assertEqual(segment.chat_messages(_minute(5)), [done])

    def test_chat_messages_skip_an_unreadable_line_with_a_warning(self) -> None:
        before, after = _message(1, "before"), _message(2, "after")
        segment = self.write(0)
        segment.chat.write_bytes(_line(before) + b'{"message_type": "text_mes\n' + _line(after))
        with self.assertLogs("wyndis_ai.segments", "WARNING") as logs:
            self.assertEqual(segment.chat_messages(_minute(5)), [before, after])
        self.assertEqual(len(logs.records), 1)

    def test_live_chat_messages_come_from_segments_without_a_digest_and_the_newest(self) -> None:
        digested, waiting, current = _message(1, "digested"), _message(61, "waiting"), _message(121, "current")
        self.write(0, digested, digest="summary")
        self.write(60, waiting)
        self.write(120, current)
        self.assertEqual(self.segments.live_chat_messages(_minute(180)), [waiting, current])

    def test_live_chat_messages_include_the_newest_segment_even_if_it_has_a_digest(self) -> None:
        early, late = _message(10, "early"), _message(50, "late")
        self.write(0, early, late, digest="summary")
        self.write(60)
        self.assertEqual(self.segments.live_chat_messages(_minute(30)), [early])
        self.assertEqual(self.segments.chat_digests(_minute(30)), [])

    def test_chat_digests_are_the_nonempty_texts_of_all_but_the_newest_segment(self) -> None:
        self.write(0, digest="first")
        self.write(60, digest="\n")
        self.write(120, digest="third")
        self.write(180)
        self.assertEqual(self.segments.chat_digests(_minute(240)), ["first", "third"])
