import tempfile
import unittest
from datetime import timedelta
from pathlib import Path

from chat_samples import VIEWER1, VIEWER9, chat_line, chat_message_at, deletion_at, deletion_line, minute_after_start
from wyndis_ai.answer.community_prompt import ChannelSegments, CommunityPromptComposer
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.answer.prompt import Prompt, Question
from wyndis_ai.client.stream_watch import StreamState
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.core.twitch_user import TwitchUser
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.notes.statements import Statement, Viewer, WholeCommunity
from wyndis_ai.notes.store import Notes
from wyndis_ai.records.chat import ChatEntry, parse_chat_line
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.sources.reader import Sources
from wyndis_ai.sources.web_mirror import WebMirror
from wyndis_ai.state.folder import State

_ARCHIVE = "https://archive.example/summary.txt"
_ALICE = Channel("alice", "https://www.twitch.tv/alice_tv")
_BOB = Channel("bob", "https://www.twitch.tv/bob_tv")
_STREAM_STATES: dict[str, StreamState] = {"alice_tv": "offline", "bob_tv": "offline"}


class CommunityPromptComposerTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        state = State(Path(temp.name))
        (state.root / "instructions.md").write_text("INSTRUCTIONS", "utf-8")
        (state.root / "shared.md").write_text("SHARED NOTES\n", "utf-8")
        (state.root / "alice.md").write_text("CHANNEL NOTES\n", "utf-8")
        community = Community("friends", [_ALICE, _BOB], ["shared.md", "alice.md"], "Europe/Amsterdam", [_ARCHIVE])
        self.segments = Segments(state.folder("chat"), parse_chat_line)
        self.speech_segments = Segments(state.folder("speech"), SpeechEntry.parse)
        self.segments_of_bob = Segments(state.folder("chat-of-bob"), parse_chat_line)
        speech_of_bob = Segments(state.folder("speech-of-bob"), SpeechEntry.parse)
        self.notes = Notes(state.folder("notes"), community.zone_info, 1000)
        self.web_mirror = WebMirror(state.folder("web-mirror"))
        self.composer = CommunityPromptComposer(
            config=AnswerConfig("instructions.md"),
            community=community,
            channel_segments=[
                ChannelSegments(_ALICE, self.segments, self.speech_segments),
                ChannelSegments(_BOB, self.segments_of_bob, speech_of_bob),
            ],
            notes=self.notes,
            sources=Sources(state, self.web_mirror),
        )

    def compose_at(self, minute: int, channel: Channel = _ALICE) -> Prompt:
        question = Question(channel, VIEWER9, "what map is this?", minute_after_start(minute))
        return self.composer.compose(question, _STREAM_STATES)

    def append_chat(self, segment: Segment[ChatEntry], minute: int, text: str) -> None:
        with segment.file.open("ab") as chat:
            chat.write(chat_line(chat_message_at(minute, text)))

    def append_speech(self, segment: Segment[SpeechEntry], minute: int, text: str) -> None:
        with segment.file.open("ab") as speech:
            speech.write(SpeechEntry(minute_after_start(minute) + timedelta(seconds=30), text).to_line())

    def test_reads_the_community_s_files_and_chat_up_to_the_time_of_the_question(self) -> None:
        self.segments.record_digest_of(self.segments.start_segment(minute_after_start(0)), "SUMMARY")
        current = self.segments.start_segment(minute_after_start(60))
        self.append_chat(current, 61, "early")
        self.append_chat(current, 90, "late")
        prompt = self.compose_at(70)
        its_channels = "Channels: twitch.tv/alice_tv, twitch.tv/bob_tv. Local time: Europe/Amsterdam."
        self.assertEqual(prompt.system_blocks, ["INSTRUCTIONS", "SHARED NOTES", "CHANNEL NOTES", its_channels])
        digests, chat = prompt.context_blocks
        self.assertIn("SUMMARY", digests)
        self.assertIn("21:01:00 Viewer1: early", chat)
        self.assertNotIn("late", chat)
        self.assertIn("Current time: 2026-12-19 21:10:00 CET", prompt.question_block)

    def test_reads_the_speech_digests_and_the_speech_up_to_the_time_of_the_question(self) -> None:
        self.speech_segments.record_digest_of(self.speech_segments.start_segment(minute_after_start(0)), "STREAM")
        self.segments.record_digest_of(self.segments.start_segment(minute_after_start(0)), "SUMMARY")
        self.append_chat(self.segments.start_segment(minute_after_start(60)), 62, "hi")
        current = self.speech_segments.start_segment(minute_after_start(60))
        self.append_speech(current, 61, "Hello chat.")
        self.append_speech(current, 90, "Good night.")
        speech_digests, chat_digests, chat_and_speech = self.compose_at(70).context_blocks
        self.assertEqual(speech_digests, '<speech_digests channel="twitch.tv/alice_tv">\nSTREAM\n</speech_digests>')
        self.assertEqual(chat_digests, '<chat_digests channel="twitch.tv/alice_tv">\nSUMMARY\n</chat_digests>')
        lines = ["21:01 [speech] Hello chat.", "21:02:00 Viewer1: hi"]
        self.assertEqual(chat_and_speech.splitlines()[1:-1], lines)

    def test_a_question_in_one_channel_sees_the_chat_of_every_channel(self) -> None:
        self.append_chat(self.segments.start_segment(minute_after_start(0)), 1, "one")
        self.append_chat(self.segments_of_bob.start_segment(minute_after_start(0)), 2, "two")
        in_alice, in_bob = self.compose_at(5, _ALICE), self.compose_at(5, _BOB)
        (chat,) = in_alice.context_blocks
        opening = '<chat_and_speech channel="twitch.tv/{}" date="2026-12-19">'
        of_alice = [opening.format("alice_tv"), "20:01:00 Viewer1: one", "</chat_and_speech>"]
        of_bob = [opening.format("bob_tv"), "20:02:00 Viewer1: two", "</chat_and_speech>"]
        self.assertEqual(chat.splitlines(), [*of_alice, *of_bob])
        self.assertEqual(
            (in_bob.system_blocks, in_bob.context_blocks), (in_alice.system_blocks, in_alice.context_blocks)
        )

    def test_a_question_in_one_channel_builds_on_the_blocks_of_a_question_in_another(self) -> None:
        of_alice = self.segments.start_segment(minute_after_start(0))
        of_bob = self.segments_of_bob.start_segment(minute_after_start(0))
        self.append_chat(of_alice, 1, "one")
        first = self.compose_at(5, _ALICE)
        self.append_chat(of_bob, 6, "two")
        second = self.compose_at(10, _BOB)
        self.append_chat(of_alice, 11, "three")
        third = self.compose_at(15, _ALICE)
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(third.context_blocks[:2], second.context_blocks)
        self.assertEqual([len(prompt.context_blocks) for prompt in (first, second, third)], [1, 2, 3])

    def test_speech_and_chat_that_arrive_between_questions_form_one_new_block(self) -> None:
        chat = self.segments.start_segment(minute_after_start(0))
        speech = self.speech_segments.start_segment(minute_after_start(0))
        self.append_chat(chat, 1, "one")
        self.append_speech(speech, 2, "Two.")
        first = self.compose_at(5)
        self.append_speech(speech, 4, "Four.")
        self.append_chat(chat, 6, "six")
        second = self.compose_at(10)
        self.append_speech(speech, 11, "Eleven.")
        third = self.compose_at(15)
        self.assertEqual(len(first.context_blocks), 1)
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(second.context_blocks[1].splitlines()[1:-1], ["20:04 [speech] Four.", "20:06:00 Viewer1: six"])
        self.assertEqual(third.context_blocks[:2], second.context_blocks)
        self.assertEqual(third.context_blocks[2].splitlines()[1:-1], ["20:11 [speech] Eleven."])

    def test_blocks_start_over_once_the_first_live_speech_segment_has_been_digested(self) -> None:
        self.append_chat(self.segments.start_segment(minute_after_start(0)), 1, "hi")
        closed = self.speech_segments.start_segment(minute_after_start(0))
        self.append_speech(closed, 2, "Last game.")
        current = self.speech_segments.start_segment(minute_after_start(60))
        self.compose_at(65)
        self.speech_segments.record_digest_of(closed, "STREAM")
        self.append_speech(current, 66, "Back again.")
        speech_digests, chat_and_speech = self.compose_at(70).context_blocks
        self.assertIn("STREAM", speech_digests)
        self.assertEqual(chat_and_speech.splitlines()[1:-1], ["20:01:00 Viewer1: hi", "21:06 [speech] Back again."])

    def test_chat_that_arrives_between_questions_forms_a_new_block_after_the_earlier_ones(self) -> None:
        segment = self.segments.start_segment(minute_after_start(0))
        self.append_chat(segment, 1, "one")
        first = self.compose_at(5)
        self.append_chat(segment, 6, "two")
        second = self.compose_at(10)
        self.append_chat(segment, 11, "three")
        third = self.compose_at(15)
        self.assertEqual(len(first.context_blocks), 1)
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(third.context_blocks[:2], second.context_blocks)
        self.assertIn("three", third.context_blocks[2])

    def test_a_message_deleted_between_questions_keeps_the_earlier_blocks_and_is_marked_in_the_new_one(self) -> None:
        segment = self.segments.start_segment(minute_after_start(0))
        self.append_chat(segment, 1, "one")
        self.append_chat(segment, 2, "two")
        first = self.compose_at(5)
        with segment.file.open("ab") as chat:
            chat.write(deletion_line(deletion_at(6, chat_message_at(1, "one"))))
        second = self.compose_at(10)
        self.append_chat(segment, 11, "three")
        third = self.compose_at(15)
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(third.context_blocks[:2], second.context_blocks)
        self.assertIn('20:06:00 [removed by a moderator] the message "one"', second.context_blocks[1])

    def test_a_question_without_new_chat_reuses_the_same_blocks(self) -> None:
        segment = self.segments.start_segment(minute_after_start(0))
        self.append_chat(segment, 1, "one")
        self.assertEqual(self.compose_at(10).context_blocks, self.compose_at(5).context_blocks)

    def test_blocks_carry_over_when_a_new_segment_starts_before_the_old_one_is_digested(self) -> None:
        closed = self.segments.start_segment(minute_after_start(0))
        self.append_chat(closed, 1, "one")
        first = self.compose_at(5)
        self.append_chat(self.segments.start_segment(minute_after_start(60)), 61, "two")
        second = self.compose_at(65)
        self.assertEqual(second.context_blocks[:1], first.context_blocks)
        self.assertEqual(len(second.context_blocks), 2)

    def test_blocks_start_over_once_the_first_live_segment_has_been_digested(self) -> None:
        closed = self.segments.start_segment(minute_after_start(0))
        self.append_chat(closed, 1, "one")
        current = self.segments.start_segment(minute_after_start(60))
        self.append_chat(current, 61, "two")
        self.compose_at(65)
        self.segments.record_digest_of(closed, "SUMMARY")
        self.append_chat(current, 66, "three")
        digests, chat = self.compose_at(70).context_blocks
        self.assertIn("SUMMARY", digests)
        self.assertIn("21:01:00 Viewer1: two\n21:06:00 Viewer1: three", chat)
        self.assertNotIn("one", chat)

    def test_without_chat_there_is_no_chat_block_before_or_after_chat_arrives(self) -> None:
        segment = self.segments.start_segment(minute_after_start(0))
        self.assertEqual(self.compose_at(5).context_blocks, [])
        self.append_chat(segment, 6, "one")
        self.assertEqual(len(self.compose_at(10).context_blocks), 1)

    def test_a_reference_page_once_mirrored_is_the_first_block_and_its_text_is_trusted(self) -> None:
        self.segments.record_digest_of(self.segments.start_segment(minute_after_start(-60)), "SUMMARY")
        self.assertEqual(len(self.compose_at(5).context_blocks), 1)
        self.web_mirror.save(_ARCHIVE, "2026-12-19 Alpha 2-1 Beta\n")
        prompt = self.compose_at(5)
        reference, digests = prompt.context_blocks
        self.assertEqual(reference, f'<reference source="{_ARCHIVE}">\n2026-12-19 Alpha 2-1 Beta\n</reference>')
        self.assertIn("SUMMARY", digests)
        self.assertEqual(prompt.trusted_texts, [*prompt.system_blocks, "2026-12-19 Alpha 2-1 Beta"])

    def write_notes(self) -> None:
        at = minute_after_start(-600)
        self.notes.append(
            [
                Statement(Viewer("200000001", "viewer1"), at, "comes from Germany"),
                Statement(Viewer("300000009", "someone_else"), at, "comes from Peru"),
                Statement(WholeCommunity(), at, "chat says gg after every round"),
            ]
        )

    def test_all_notes_are_one_block_between_the_digests_and_the_chat(self) -> None:
        self.segments.record_digest_of(self.segments.start_segment(minute_after_start(-60)), "SUMMARY")
        self.append_chat(self.segments.start_segment(minute_after_start(0)), 1, "hi")
        self.write_notes()
        digests, notes, chat = self.compose_at(5).context_blocks
        expected = (
            "<community_notes>\n"
            "community\n2026-12-19 10:00 chat says gg after every round\n\n"
            "viewer someone_else\n2026-12-19 10:00 comes from Peru\n\n"
            "viewer viewer1\n2026-12-19 10:00 comes from Germany\n"
            "</community_notes>"
        )
        self.assertEqual(notes, expected)
        self.assertTrue(digests.startswith("<chat_digests") and chat.startswith("<chat_and_speech"))

    def test_the_asker_is_matched_to_their_notes_by_id_and_never_by_name(self) -> None:
        self.write_notes()
        renamed, under_an_old_login = (
            TwitchUser("200000001", "kankyaku", "観客"),
            TwitchUser("200000009", "viewer1", "viewer1"),
        )
        for asker, heading in ((renamed, "viewer viewer1"), (under_an_old_login, "none")):
            with self.subTest(asker=asker):
                question = Question(_ALICE, asker, "where am I from?", minute_after_start(5))
                lines = self.composer.compose(question, _STREAM_STATES).question_block.split("\n")
                self.assertEqual(lines[4], f"Community notes about the asker: {heading}")

    def test_the_context_is_the_same_whoever_asks(self) -> None:
        self.append_chat(self.segments.start_segment(minute_after_start(0)), 1, "hi")
        self.write_notes()
        asked_at = minute_after_start(5)
        by_one = self.composer.compose(Question(_ALICE, VIEWER1, "where am I from?", asked_at), _STREAM_STATES)
        viewer8 = TwitchUser("200000008", "viewer8", "Viewer8")
        by_another = self.composer.compose(Question(_ALICE, viewer8, "what map is this?", asked_at), _STREAM_STATES)
        self.assertEqual(by_another.context_blocks, by_one.context_blocks)
        self.assertEqual(len(by_one.context_blocks), 2)
