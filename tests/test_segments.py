import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from chat_samples import START, chat_line, chat_message_at, minute_after_start
from folders import folder_at
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.records.chat import ChatEntry, ChatMessage, parse_chat_line

_ROOM_STATE = b'{"message_type": "room_state", "channel_id": "100000001"}\n'


class SegmentsTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(folder_at(Path(temp.name) / "channel"), parse_chat_line)

    def write(self, minute: int, *messages: ChatMessage, digest: str | None = None) -> Segment[ChatEntry]:
        segment = self.segments.start_segment(minute_after_start(minute))
        segment.file.write_bytes(b"".join(chat_line(message) for message in messages))
        if digest is not None:
            self.segments.record_digest_of(segment, digest)
        return segment

    def test_missing_directory_has_nothing(self) -> None:
        self.assertEqual(self.segments.before(START), [])
        self.assertEqual(self.segments.live_segments(START), [])
        self.assertEqual(self.segments.digest_entries(), [])

    def test_start_segment_names_the_file_by_its_utc_start(self) -> None:
        amsterdam = datetime(2026, 12, 19, 20, tzinfo=timezone(timedelta(hours=1)))
        segment = self.segments.start_segment(amsterdam)
        self.assertEqual(segment.file, self.segments.root / "segments" / "20261219T190000Z.jsonl")
        with self.assertRaises(FileExistsError):
            self.segments.start_segment(START)

    def test_the_newest_segment_at_a_moment_is_the_last_one_started_by_then(self) -> None:
        _, second, _ = self.write(0), self.write(60), self.write(120)
        self.assertEqual(self.segments.newest_or_first_segment(minute_after_start(90)), second)

    def test_without_a_segment_by_the_moment_the_first_one_is_started_at_it(self) -> None:
        first = self.segments.newest_or_first_segment(minute_after_start(5))
        self.assertEqual(first.file.name, "20261219T190500Z.jsonl")
        self.assertEqual(self.segments.before(minute_after_start(5)), [first])

    def test_before_lists_segments_started_at_or_before_the_moment_oldest_first(self) -> None:
        third, first, second = self.write(120), self.write(0), self.write(60)
        self.assertEqual(self.segments.before(minute_after_start(90)), [first, second])
        self.assertEqual(self.segments.before(minute_after_start(120)), [first, second, third])

    def test_entries_stop_at_the_moment_and_skip_lines_that_are_not_entries(self) -> None:
        early, late = chat_message_at(1, "early"), chat_message_at(3, "late")
        segment = self.write(0)
        segment.file.write_bytes(_ROOM_STATE + chat_line(early) + chat_line(late))
        self.assertEqual(segment.entries(minute_after_start(2)), [early])
        self.assertEqual(segment.entries(minute_after_start(3)), [early, late])

    def test_entries_ignore_a_line_still_being_written(self) -> None:
        done = chat_message_at(1, "done")
        segment = self.write(0)
        segment.file.write_bytes(chat_line(done) + chat_line(chat_message_at(2, "partial")).rstrip(b"\n"))
        self.assertEqual(segment.entries(minute_after_start(5)), [done])

    def test_entries_skip_an_unreadable_line_with_a_warning(self) -> None:
        before, after = chat_message_at(1, "before"), chat_message_at(2, "after")
        segment = self.write(0)
        segment.file.write_bytes(chat_line(before) + b'{"message_type": "text_mes\n' + chat_line(after))
        with self.assertLogs("wyndis_ai.journal.segments", "WARNING") as logs:
            self.assertEqual(segment.entries(minute_after_start(5)), [before, after])
        self.assertEqual(len(logs.records), 1)

    def test_live_segments_are_those_awaiting_a_digest_and_the_newest(self) -> None:
        self.write(0, digest="summary")
        waiting, newest = self.write(60), self.write(120)
        self.assertEqual(self.segments.live_segments(minute_after_start(180)), [waiting, newest])

    def test_live_segments_include_the_newest_segment_even_if_it_has_been_digested(self) -> None:
        digested_since = self.write(0, digest="summary")
        self.write(60)
        self.assertEqual(self.segments.live_segments(minute_after_start(30)), [digested_since])

    def test_closed_segments_awaiting_digest_are_all_but_the_newest_after_the_last_digested_one(self) -> None:
        self.write(0, digest="first")
        waiting = self.write(60)
        self.write(120)
        self.assertEqual(self.segments.closed_segments_awaiting_digest(minute_after_start(180)), [waiting])
        self.assertEqual(self.segments.closed_segments_awaiting_digest(minute_after_start(90)), [])

    def test_recording_a_digest_marks_every_older_segment_as_digested_too(self) -> None:
        self.write(0)
        second = self.write(60)
        waiting = self.write(120)
        self.write(180)
        self.segments.record_digest_of(second, "second")
        self.assertEqual(self.segments.closed_segments_awaiting_digest(minute_after_start(240)), [waiting])

    def test_finished_files_are_the_digested_segments_closed_by_the_moment(self) -> None:
        first, second, waiting = self.write(0), self.write(60), self.write(120)
        self.write(180)
        self.assertEqual(self.segments.finished_files(minute_after_start(240)), [])
        self.segments.record_digest_of(second, "second")
        self.assertEqual(self.segments.finished_files(minute_after_start(240)), [first.file, second.file])
        self.assertEqual(self.segments.finished_files(minute_after_start(119)), [first.file])
        self.segments.record_digest_of(waiting, "third")
        self.assertEqual(self.segments.finished_files(minute_after_start(59)), [])

    def test_the_newest_segment_is_never_finished_even_if_it_has_been_digested(self) -> None:
        self.write(0, digest="summary")
        self.assertEqual(self.segments.finished_files(minute_after_start(60)), [])

    def test_digest_entries_are_what_was_recorded_oldest_first_without_the_empty_ones(self) -> None:
        self.write(0, digest="2026-12-19 20:00 to 20:30\nfirst\n")
        self.write(60, digest="\n")
        self.write(120, digest="2026-12-19 22:00 to 22:30\nthird\n")
        self.write(180)
        expected = ["2026-12-19 20:00 to 20:30\nfirst", "2026-12-19 22:00 to 22:30\nthird"]
        self.assertEqual(self.segments.digest_entries(), expected)
        self.assertEqual(self.segments.digest_file.read_text("utf-8"), "\n\n".join(expected) + "\n")

    def test_digest_entries_of_a_hand_edited_file_are_split_at_blank_lines(self) -> None:
        self.segments.root.mkdir(parents=True)
        self.segments.digest_file.write_text("\nfirst\nline\n\n \n\nsecond\n\n", "utf-8")
        self.assertEqual(self.segments.digest_entries(), ["first\nline", "second"])

    def test_recording_digests_leaves_one_digest_file_one_marker_and_the_segments(self) -> None:
        self.write(0, digest="first")
        self.write(60, digest="second")
        self.write(120)
        names = sorted(file.name for file in self.segments.root.iterdir())
        self.assertEqual(names, ["digest.md", "digested-until.txt", "segments"])
        self.assertEqual(len(list((self.segments.root / "segments").iterdir())), 3)
