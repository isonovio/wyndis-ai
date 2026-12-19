import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from chat_samples import START, chat_line, chat_message_at, minute_after_start
from wyndis_ai.records import ChatMessage
from wyndis_ai.segments import Segment, Segments

_ROOM_STATE = b'{"message_type": "room_state", "channel_id": "100000001"}\n'


class SegmentsTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(Path(temp.name) / "channel")

    def write(self, minute: int, *messages: ChatMessage, digest: str | None = None) -> Segment:
        segment = self.segments.start_segment(minute_after_start(minute))
        segment.chat.write_bytes(b"".join(chat_line(message) for message in messages))
        if digest is not None:
            segment.digest_file.write_text(digest, "utf-8")
        return segment

    def test_missing_directory_has_nothing(self) -> None:
        self.assertEqual(self.segments.before(START), [])
        self.assertEqual(self.segments.live_chat_messages(START), [])
        self.assertEqual(self.segments.chat_digests(START), [])

    def test_start_segment_names_the_file_by_its_utc_start(self) -> None:
        amsterdam = datetime(2026, 12, 19, 20, tzinfo=timezone(timedelta(hours=1)))
        segment = self.segments.start_segment(amsterdam)
        self.assertEqual(segment.chat.name, "20261219T190000Z.jsonl")
        self.assertEqual(segment.digest_file.name, "20261219T190000Z.md")
        with self.assertRaises(FileExistsError):
            self.segments.start_segment(START)

    def test_before_lists_segments_started_at_or_before_the_moment_oldest_first(self) -> None:
        third, first, second = self.write(120), self.write(0), self.write(60)
        self.assertEqual(self.segments.before(minute_after_start(90)), [first, second])
        self.assertEqual(self.segments.before(minute_after_start(120)), [first, second, third])

    def test_chat_messages_stop_at_the_moment_and_skip_other_line_types(self) -> None:
        early, late = chat_message_at(1, "early"), chat_message_at(3, "late")
        segment = self.write(0)
        segment.chat.write_bytes(_ROOM_STATE + chat_line(early) + chat_line(late))
        self.assertEqual(segment.chat_messages(minute_after_start(2)), [early])
        self.assertEqual(segment.chat_messages(minute_after_start(3)), [early, late])

    def test_chat_messages_ignore_a_line_still_being_written(self) -> None:
        done = chat_message_at(1, "done")
        segment = self.write(0)
        segment.chat.write_bytes(chat_line(done) + chat_line(chat_message_at(2, "partial")).rstrip(b"\n"))
        self.assertEqual(segment.chat_messages(minute_after_start(5)), [done])

    def test_chat_messages_skip_an_unreadable_line_with_a_warning(self) -> None:
        before, after = chat_message_at(1, "before"), chat_message_at(2, "after")
        segment = self.write(0)
        segment.chat.write_bytes(chat_line(before) + b'{"message_type": "text_mes\n' + chat_line(after))
        with self.assertLogs("wyndis_ai.segments", "WARNING") as logs:
            self.assertEqual(segment.chat_messages(minute_after_start(5)), [before, after])
        self.assertEqual(len(logs.records), 1)

    def test_live_chat_messages_come_from_segments_without_a_digest_and_the_newest(self) -> None:
        digested, waiting, current = (
            chat_message_at(1, "digested"),
            chat_message_at(61, "waiting"),
            chat_message_at(121, "current"),
        )
        self.write(0, digested, digest="summary")
        self.write(60, waiting)
        self.write(120, current)
        self.assertEqual(self.segments.live_chat_messages(minute_after_start(180)), [waiting, current])

    def test_live_chat_messages_include_the_newest_segment_even_if_it_has_a_digest(self) -> None:
        early, late = chat_message_at(10, "early"), chat_message_at(50, "late")
        self.write(0, early, late, digest="summary")
        self.write(60)
        self.assertEqual(self.segments.live_chat_messages(minute_after_start(30)), [early])
        self.assertEqual(self.segments.chat_digests(minute_after_start(30)), [])

    def test_chat_digests_are_the_nonempty_texts_of_all_but_the_newest_segment(self) -> None:
        self.write(0, digest="first")
        self.write(60, digest="\n")
        self.write(120, digest="third")
        self.write(180)
        self.assertEqual(self.segments.chat_digests(minute_after_start(240)), ["first", "third"])

    def test_save_digest_writes_the_digest_file_and_leaves_nothing_else_behind(self) -> None:
        segment = self.write(0)
        segment.save_digest("first")
        segment.save_digest("second")
        self.assertEqual(segment.digest_file.read_text("utf-8"), "second")
        self.assertEqual(
            sorted(path.name for path in self.segments.root.iterdir()),
            sorted([segment.chat.name, segment.digest_file.name]),
        )

    def test_closed_segments_without_digest_are_all_but_the_newest_that_have_no_digest_file(self) -> None:
        self.write(0, digest="first")
        waiting = self.write(60)
        self.write(120)
        self.assertEqual(self.segments.closed_segments_without_digest(minute_after_start(180)), [waiting])
        self.assertEqual(self.segments.closed_segments_without_digest(minute_after_start(90)), [])
