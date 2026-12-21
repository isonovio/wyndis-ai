import tempfile
import unittest
from datetime import UTC, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

from chat_samples import START, minute_after_start
from folders import folder_at
from wyndis_ai.client.claude import Claude, ClaudeError, ClaudeResponse
from wyndis_ai.journal.digest import DigestComposer
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.speech.memory import SpeechMemory

_LOGGER = "wyndis_ai.speech.memory"


def _reply(text: str, stop_reason: str = "end_turn") -> ClaudeResponse:
    return ClaudeResponse(text, "claude-opus-5-5", stop_reason, 40, 0, 0, 25)


def _said(minute: int, text: str) -> SpeechEntry:
    return SpeechEntry(minute_after_start(minute), text)


class SpeechMemoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(folder_at(Path(temp.name) / "speech" / "demo"), SpeechEntry.parse)
        self.send_message = AsyncMock(return_value=_reply("SUMMARY"))
        claude = cast(Claude, SimpleNamespace(send_message=self.send_message))
        self.memory = SpeechMemory(
            self.segments, claude, DigestComposer("DIGEST INSTRUCTIONS", lambda: ["CHANNEL NOTES"], UTC)
        )

    def closed_segment(self, *entries: SpeechEntry) -> Segment[SpeechEntry]:
        segment = self.segments.start_segment(START)
        segment.file.write_bytes(b"".join(entry.to_line() for entry in entries))
        return segment

    def awaiting_digest(self) -> list[Segment[SpeechEntry]]:
        self.segments.start_segment(START + timedelta(days=1))
        return self.segments.closed_segments_awaiting_digest(START + timedelta(days=2))

    async def test_files_the_digest_entry_and_marks_the_segment_as_digested(self) -> None:
        segment = self.closed_segment(_said(1, "Welcome in."), _said(185, "That was the last game, good night."))
        self.send_message.return_value = _reply("The streamer said good night after the last game.")
        await self.memory.remember(segment)
        entry = "2026-12-19 19:01 to 22:05\nThe streamer said good night after the last game."
        self.assertEqual(self.segments.digest_entries(), [entry])
        self.assertEqual(self.awaiting_digest(), [])

    async def test_asks_once_for_the_digest_of_the_speech_by_the_minute(self) -> None:
        await self.memory.remember(self.closed_segment(_said(1, "Welcome in."), _said(1, "We start with FACEIT.")))
        self.send_message.assert_awaited_once()
        sent = self.send_message.await_args_list[0].kwargs
        speech_block = '<speech date="2026-12-19">\n19:01 Welcome in. We start with FACEIT.\n</speech>'
        self.assertEqual(sent["system_blocks"], ["DIGEST INSTRUCTIONS", "CHANNEL NOTES"])
        self.assertEqual(sent["uncached_user_block"], f"{speech_block}\nWrite the digest of the speech above.")
        self.assertEqual(sent["cached_user_blocks"], [])
        self.assertNotIn("reply_schema", sent)

    async def test_a_segment_without_speech_is_marked_as_digested_without_asking_the_model(self) -> None:
        await self.memory.remember(self.closed_segment())
        self.send_message.assert_not_awaited()
        self.assertEqual((self.segments.digest_entries(), self.awaiting_digest()), ([], []))

    async def test_a_reply_that_adds_nothing_files_nothing_and_marks_the_segment_as_digested(self) -> None:
        self.send_message.return_value = _reply("NOTHING")
        await self.memory.remember(self.closed_segment(_said(1, "Okay.")))
        self.assertEqual((self.segments.digest_entries(), self.awaiting_digest()), ([], []))

    async def test_when_the_request_fails_nothing_is_filed_and_the_segment_still_awaits_its_digest(self) -> None:
        segment = self.closed_segment(_said(1, "Welcome in."))
        self.send_message.side_effect = ClaudeError("overloaded")
        with self.assertRaisesRegex(ClaudeError, "overloaded"):
            await self.memory.remember(segment)
        self.assertEqual(self.segments.digest_entries(), [])
        self.send_message.side_effect = None
        await self.memory.remember(segment)
        self.assertEqual(len(self.segments.digest_entries()), 1)
        self.assertEqual(self.awaiting_digest(), [])

    async def test_a_digest_that_did_not_end_normally_is_used_as_it_is_with_a_warning(self) -> None:
        self.send_message.return_value = _reply("PARTIAL", stop_reason="max_tokens")
        with self.assertLogs(_LOGGER, "WARNING") as logs:
            await self.memory.remember(self.closed_segment(_said(1, "Welcome in.")))
        self.assertEqual(logs.output, [f"WARNING:{_LOGGER}:demo: a reply ended with max_tokens"])
        self.assertEqual(self.segments.digest_entries(), ["2026-12-19 19:01 to 19:01\nPARTIAL"])
