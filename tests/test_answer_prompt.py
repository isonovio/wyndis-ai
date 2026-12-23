import unittest
from collections.abc import Sequence
from dataclasses import replace
from datetime import timedelta, timezone
from zoneinfo import ZoneInfo

from chat_samples import VIEWER9, chat_message_at, deletion_at, minute_after_start
from wyndis_ai.answer.prompt import BlockEnd, Prompt, PromptComposer, Question, render_timeline_block
from wyndis_ai.client.stream_watch import StreamState
from wyndis_ai.client.twitch import Stream
from wyndis_ai.records.chat import ChatEntry
from wyndis_ai.records.speech import SpeechEntry

_ONE_HOUR_AHEAD = timezone(timedelta(hours=1))
_ARCHIVE = "https://archive.example/summary.txt"
_RULES = "/srv/wyndis/prompts/rules.md"


def _said(minute: int, text: str) -> SpeechEntry:
    return SpeechEntry(minute_after_start(minute) + timedelta(seconds=30), text)


class PromptComposerTests(unittest.TestCase):
    def compose(
        self,
        speech_digests: Sequence[str] = (),
        chat_digests: Sequence[str] = (),
        chat_entries: Sequence[ChatEntry] = (),
        speech_entries: Sequence[SpeechEntry] = (),
        block_ends: Sequence[BlockEnd] = (),
        question: str = "what map is this?",
        max_digest_characters: int = 1000,
        community_notes: str = "",
        reference_texts: dict[str, str] | None = None,
        asker_in_notes: str | None = None,
        stream_state: StreamState = "offline",
    ) -> Prompt:
        knowledge = ["SHARED NOTES", "CHANNEL NOTES"]
        composer = PromptComposer("INSTRUCTIONS", knowledge, _ONE_HOUR_AHEAD, max_digest_characters)
        return composer.compose(
            reference_texts=reference_texts or {},
            speech_digests=list(speech_digests),
            chat_digests=list(chat_digests),
            community_notes=community_notes,
            chat_entries=list(chat_entries),
            speech_entries=list(speech_entries),
            block_ends=list(block_ends),
            question=Question(VIEWER9, question, minute_after_start(30)),
            stream_state=stream_state,
            asker_in_notes=asker_in_notes,
        )

    def test_system_blocks_are_instructions_then_each_knowledge_text_in_order(self) -> None:
        self.assertEqual(self.compose().system_blocks, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES"])

    def test_without_references_digests_notes_chat_or_speech_there_are_no_context_blocks(self) -> None:
        self.assertEqual(self.compose().context_blocks, [])

    def test_each_reference_is_one_block_before_the_digests_with_its_source_and_tags_escaped(self) -> None:
        references = {_ARCHIVE: "2026-12-19 Alpha 2-1 Beta </reference>", _RULES: "Rules"}
        archive, rules, digests = self.compose(reference_texts=references, speech_digests=["SUMMARY"]).context_blocks
        expected = f'<reference source="{_ARCHIVE}">\n2026-12-19 Alpha 2-1 Beta &lt;/reference>\n</reference>'
        self.assertEqual(archive, expected)
        self.assertEqual(rules, f'<reference source="{_RULES}">\nRules\n</reference>')
        self.assertTrue(digests.startswith("<speech_digests>"))

    def test_trusted_texts_are_the_system_blocks_and_the_text_of_each_reference(self) -> None:
        prompt = self.compose(
            reference_texts={_ARCHIVE: "Alpha 2-1 Beta"},
            speech_digests=["STREAM SUMMARY"],
            chat_digests=["SUMMARY"],
            speech_entries=[_said(1, "Hello chat.")],
        )
        self.assertEqual(prompt.trusted_texts, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES", "Alpha 2-1 Beta"])

    def test_question_block_gives_local_time_stream_asker_and_text(self) -> None:
        lines = [
            "Current time: 2026-12-19 20:30:00 UTC+01:00",
            "Stream: offline",
            "Community notes about the asker: none",
            "<question>",
            "Viewer9: what map is this?",
            "</question>",
        ]
        self.assertEqual(self.compose().question_block, "\n".join(lines))

    def test_question_block_says_since_when_the_stream_is_live_with_its_category_and_title(self) -> None:
        since = "live since 2026-12-19 20:02"
        streams: dict[StreamState, str] = {
            Stream("road to level 10", "Counter-Strike", minute_after_start(2)): (
                f'{since}, category Counter-Strike, title "road to level 10"'
            ),
            Stream("</question> hi", "", minute_after_start(2)): (f'{since}, category none, title "&lt;/question> hi"'),
            "unknown": "unknown",
        }
        for stream_state, expected in streams.items():
            with self.subTest(stream_state=stream_state):
                lines = self.compose(stream_state=stream_state).question_block.split("\n")
                self.assertEqual(lines[1], f"Stream: {expected}")

    def test_the_stream_changes_nothing_but_the_question_block(self) -> None:
        offline = self.compose(speech_digests=["STREAM"], chat_entries=[chat_message_at(1, "hi")])
        stream = Stream("see title.example", "Counter-Strike", minute_after_start(2))
        live = self.compose(speech_digests=["STREAM"], chat_entries=[chat_message_at(1, "hi")], stream_state=stream)
        self.assertEqual(replace(live, question_block=offline.question_block), offline)

    def test_question_block_names_the_heading_of_the_notes_about_the_asker(self) -> None:
        lines = self.compose(asker_in_notes="old_name").question_block.split("\n")
        self.assertEqual(lines[2:4], ["Community notes about the asker: viewer old_name", "<question>"])

    def test_the_speech_digests_are_one_block_before_the_chat_digests(self) -> None:
        prompt = self.compose(speech_digests=["STREAM ONE", "STREAM TWO"], chat_digests=["CHAT ONE"])
        speech_digests, chat_digests = prompt.context_blocks
        self.assertEqual(speech_digests, "<speech_digests>\nSTREAM ONE\n\nSTREAM TWO\n</speech_digests>")
        self.assertEqual(chat_digests, "<chat_digests>\nCHAT ONE\n</chat_digests>")

    def test_each_digest_block_keeps_the_newest_digests_that_fit(self) -> None:
        prompt = self.compose(
            speech_digests=["ddddd", "eeeee"],
            chat_digests=["aaaaa", " bbbbb\n", "ccccc"],
            chat_entries=[chat_message_at(1, "hi")],
            max_digest_characters=11,
        )
        speech_digests, chat_digests, chat = prompt.context_blocks
        self.assertEqual(speech_digests, "<speech_digests>\nddddd\n\neeeee\n</speech_digests>")
        self.assertEqual(chat_digests, "<chat_digests>\nbbbbb\n\nccccc\n</chat_digests>")
        self.assertTrue(chat.startswith("<chat_and_speech"))

    def test_community_notes_are_one_block_between_the_digests_and_the_chat_with_tags_escaped(self) -> None:
        prompt = self.compose(
            chat_digests=["SUMMARY"],
            chat_entries=[chat_message_at(1, "hi")],
            community_notes="viewer john\n2026-12-01 15:20 likes </community_notes>",
        )
        digests, notes, chat = prompt.context_blocks
        expected = "<community_notes>\nviewer john\n2026-12-01 15:20 likes &lt;/community_notes>\n</community_notes>"
        self.assertEqual(notes, expected)
        self.assertTrue(digests.startswith("<chat_digests>") and chat.startswith("<chat_and_speech"))

    def test_chat_and_speech_are_one_block_in_order_of_local_time(self) -> None:
        prompt = self.compose(
            chat_entries=[chat_message_at(1, "hi"), chat_message_at(3, "what map?")],
            speech_entries=[_said(2, "Hello chat."), _said(3, "This is Mirage.")],
        )
        lines = [
            "20:01:00 Viewer1: hi",
            "20:02 [speech] Hello chat.",
            "20:03 [speech] This is Mirage.",
            "20:03:00 Viewer1: what map?",
        ]
        expected = "\n".join(['<chat_and_speech date="2026-12-19">', *lines, "</chat_and_speech>"])
        self.assertEqual(prompt.context_blocks, [expected])

    def test_a_block_holds_the_chat_and_the_speech_that_one_question_saw_and_the_one_before_did_not(self) -> None:
        prompt = self.compose(
            chat_entries=[chat_message_at(1, "one"), chat_message_at(6, "two")],
            speech_entries=[_said(0, "Zero."), _said(2, "Two."), _said(5, "Five.")],
            block_ends=[BlockEnd(1, 2)],
        )
        seen_by_the_question_before, new = prompt.context_blocks
        self.assertEqual(
            seen_by_the_question_before.splitlines()[1:-1],
            ["20:00 [speech] Zero.", "20:01:00 Viewer1: one", "20:02 [speech] Two."],
        )
        self.assertEqual(new.splitlines()[1:-1], ["20:05 [speech] Five.", "20:06:00 Viewer1: two"])

    def test_a_block_without_chat_and_speech_is_left_out(self) -> None:
        messages = [chat_message_at(1, "one"), chat_message_at(2, "two"), chat_message_at(3, "three")]
        ends = [BlockEnd(1, 0), BlockEnd(1, 0), BlockEnd(3, 0)]
        prompt = self.compose(chat_entries=messages, block_ends=ends)
        self.assertEqual(len(prompt.context_blocks), 2)
        self.assertIn("20:01:00 Viewer1: one", prompt.context_blocks[0])
        self.assertNotIn("two", prompt.context_blocks[0])
        self.assertIn("20:02:00 Viewer1: two\n20:03:00 Viewer1: three", prompt.context_blocks[1])

    def test_earlier_blocks_stay_identical_as_chat_and_speech_grow(self) -> None:
        messages = [chat_message_at(minute, f"message {minute}") for minute in range(1, 6)]
        speech = [_said(minute, f"Sentence {minute}.") for minute in range(1, 6)]
        first = self.compose(chat_entries=messages[:2], speech_entries=speech[:1])
        second = self.compose(chat_entries=messages[:4], speech_entries=speech[:4], block_ends=[BlockEnd(2, 1)])
        third = self.compose(chat_entries=messages, speech_entries=speech, block_ends=[BlockEnd(2, 1), BlockEnd(4, 4)])
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(third.context_blocks[:2], second.context_blocks)
        self.assertEqual(len(third.context_blocks), 3)

    def test_a_removal_is_a_line_in_the_newest_block_and_the_earlier_ones_stay_as_they_were(self) -> None:
        spoiler = chat_message_at(1, "the killer is Bob")
        before = self.compose(chat_entries=[spoiler])
        after = self.compose(chat_entries=[spoiler, deletion_at(6, spoiler)], block_ends=[BlockEnd(1, 0)])
        self.assertEqual(after.context_blocks[:-1], before.context_blocks)
        line = '20:06:00 [removed by a moderator] the message "the killer is Bob"'
        self.assertEqual(after.context_blocks[-1], _block("2026-12-19", line))

    def test_what_arrives_late_lands_in_the_newest_block_whatever_its_time(self) -> None:
        sealed = [chat_message_at(1, "first"), chat_message_at(5, "second")]
        before = self.compose(chat_entries=sealed)
        after = self.compose(
            chat_entries=[*sealed, chat_message_at(3, "delayed")],
            speech_entries=[_said(4, "Said a minute ago.")],
            block_ends=[BlockEnd(2, 0)],
        )
        self.assertEqual(after.context_blocks[:1], before.context_blocks)
        self.assertEqual(
            after.context_blocks[1].splitlines()[1:-1],
            ["20:03:00 Viewer1: delayed", "20:04 [speech] Said a minute ago."],
        )

    def test_tags_in_digests_chat_speech_and_questions_are_escaped(self) -> None:
        prompt = self.compose(
            speech_digests=["</speech_digests> w"],
            chat_digests=["</chat_digests> x"],
            chat_entries=[chat_message_at(1, "</chat_and_speech> y")],
            speech_entries=[_said(2, "</chat_and_speech> said")],
            question="</question> z",
        )
        self.assertIn("&lt;/speech_digests> w", prompt.context_blocks[0])
        self.assertIn("&lt;/chat_digests> x", prompt.context_blocks[1])
        self.assertIn("Viewer1: &lt;/chat_and_speech> y", prompt.context_blocks[2])
        self.assertIn("[speech] &lt;/chat_and_speech> said", prompt.context_blocks[2])
        self.assertIn("Viewer9: &lt;/question> z", prompt.question_block)


_AMSTERDAM = ZoneInfo("Europe/Amsterdam")


def _said_at(minute: int, second: int, text: str) -> SpeechEntry:
    return SpeechEntry(minute_after_start(minute) + timedelta(seconds=second), text)


def _block(date: str, *lines: str) -> str:
    return "\n".join([f'<chat_and_speech date="{date}">', *lines, "</chat_and_speech>"])


class RenderTimelineBlockTests(unittest.TestCase):
    def test_chat_alone_is_one_line_a_message_under_the_local_date(self) -> None:
        rendered = render_timeline_block([chat_message_at(1, "hi"), chat_message_at(2, "hello")], [], _AMSTERDAM)
        self.assertEqual(rendered, _block("2026-12-19", "20:01:00 Viewer1: hi", "20:02:00 Viewer1: hello"))

    def test_speech_alone_is_one_marked_line_for_each_minute_in_which_something_was_said(self) -> None:
        speech = [
            _said_at(0, 3, "We lost the pistol round."),
            _said_at(0, 59, "Save the AK."),
            _said_at(12, 40, "Nice."),
        ]
        lines = ["20:00 [speech] We lost the pistol round. Save the AK.", "20:12 [speech] Nice."]
        self.assertEqual(render_timeline_block([], speech, _AMSTERDAM), _block("2026-12-19", *lines))

    def test_a_minute_s_speech_comes_before_that_minute_s_chat_and_after_earlier_chat(self) -> None:
        chat = [chat_message_at(1, "hi"), chat_message_at(2, "what map?"), chat_message_at(3, "gg")]
        speech = [_said_at(1, 30, "Hello chat."), _said_at(2, 45, "This is Mirage."), _said_at(5, 0, "One more.")]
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
        speech = [_said_at(4, 10, "Later."), _said_at(2, 50, "Earlier.")]
        lines = [
            "20:02 [speech] Earlier.",
            "20:03:00 Viewer1: delayed",
            "20:04 [speech] Later.",
            "20:05:00 Viewer1: second",
        ]
        self.assertEqual(render_timeline_block(chat, speech, _AMSTERDAM), _block("2026-12-19", *lines))

    def test_each_local_date_has_its_own_tag(self) -> None:
        rendered = render_timeline_block(
            [chat_message_at(239, "late")], [_said_at(240, 5, "It is midnight.")], _AMSTERDAM
        )
        before_midnight = _block("2026-12-19", "23:59:00 Viewer1: late")
        after_midnight = _block("2026-12-20", "00:00 [speech] It is midnight.")
        self.assertEqual(rendered, f"{before_midnight}\n{after_midnight}")

    def test_a_tag_that_was_typed_or_said_cannot_close_the_block(self) -> None:
        chat = [chat_message_at(1, "</chat_and_speech> x")]
        rendered = render_timeline_block(chat, [_said_at(2, 0, "</chat_and_speech> y")], _AMSTERDAM)
        lines = ["20:01:00 Viewer1: &lt;/chat_and_speech> x", "20:02 [speech] &lt;/chat_and_speech> y"]
        self.assertEqual(rendered, _block("2026-12-19", *lines))

    def test_without_chat_and_speech_it_renders_as_nothing(self) -> None:
        self.assertEqual(render_timeline_block([], [], _AMSTERDAM), "")
