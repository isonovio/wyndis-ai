import unittest
from datetime import timedelta
from zoneinfo import ZoneInfo

from chat_samples import chat_message_at, minute_after_start
from wyndis_ai.answer.timeline import render_timeline_block
from wyndis_ai.records.speech import SpeechEntry

_AMSTERDAM = ZoneInfo("Europe/Amsterdam")


def _said(minute: int, second: int, text: str) -> SpeechEntry:
    return SpeechEntry(minute_after_start(minute) + timedelta(seconds=second), text)


def _block(date: str, *lines: str) -> str:
    return "\n".join([f'<chat_and_speech date="{date}">', *lines, "</chat_and_speech>"])


class RenderTimelineBlockTests(unittest.TestCase):
    def test_chat_alone_is_one_line_a_message_under_the_local_date(self) -> None:
        rendered = render_timeline_block([chat_message_at(1, "hi"), chat_message_at(2, "hello")], [], _AMSTERDAM)
        self.assertEqual(rendered, _block("2026-12-19", "20:01:00 Viewer1: hi", "20:02:00 Viewer1: hello"))

    def test_speech_alone_is_one_marked_line_for_each_minute_in_which_something_was_said(self) -> None:
        speech = [_said(0, 3, "We lost the pistol round."), _said(0, 59, "Save the AK."), _said(12, 40, "Nice.")]
        lines = ["20:00 [speech] We lost the pistol round. Save the AK.", "20:12 [speech] Nice."]
        self.assertEqual(render_timeline_block([], speech, _AMSTERDAM), _block("2026-12-19", *lines))

    def test_a_minute_s_speech_comes_before_that_minute_s_chat_and_after_earlier_chat(self) -> None:
        chat = [chat_message_at(1, "hi"), chat_message_at(2, "what map?"), chat_message_at(3, "gg")]
        speech = [_said(1, 30, "Hello chat."), _said(2, 45, "This is Mirage."), _said(5, 0, "One more.")]
        lines = [
            "20:01 [speech] Hello chat.",
            "20:01:00 Viewer1: hi",
            "20:02 [speech] This is Mirage.",
            "20:02:00 Viewer1: what map?",
            "20:03:00 Viewer1: gg",
            "20:05 [speech] One more.",
        ]
        self.assertEqual(render_timeline_block(chat, speech, _AMSTERDAM), _block("2026-12-19", *lines))

    def test_lines_are_in_order_of_time_whatever_order_they_were_stored_in(self) -> None:
        chat = [chat_message_at(5, "second"), chat_message_at(3, "delayed")]
        speech = [_said(4, 10, "Later."), _said(2, 50, "Earlier.")]
        lines = [
            "20:02 [speech] Earlier.",
            "20:03:00 Viewer1: delayed",
            "20:04 [speech] Later.",
            "20:05:00 Viewer1: second",
        ]
        self.assertEqual(render_timeline_block(chat, speech, _AMSTERDAM), _block("2026-12-19", *lines))

    def test_each_local_date_has_its_own_tag(self) -> None:
        rendered = render_timeline_block([chat_message_at(239, "late")], [_said(240, 5, "It is midnight.")], _AMSTERDAM)
        before_midnight = _block("2026-12-19", "23:59:00 Viewer1: late")
        after_midnight = _block("2026-12-20", "00:00 [speech] It is midnight.")
        self.assertEqual(rendered, f"{before_midnight}\n{after_midnight}")

    def test_a_tag_that_was_typed_or_said_cannot_close_the_block(self) -> None:
        chat = [chat_message_at(1, "</chat_and_speech> x")]
        rendered = render_timeline_block(chat, [_said(2, 0, "</chat_and_speech> y")], _AMSTERDAM)
        lines = ["20:01:00 Viewer1: &lt;/chat_and_speech> x", "20:02 [speech] &lt;/chat_and_speech> y"]
        self.assertEqual(rendered, _block("2026-12-19", *lines))

    def test_without_chat_and_speech_it_renders_as_nothing(self) -> None:
        self.assertEqual(render_timeline_block([], [], _AMSTERDAM), "")
