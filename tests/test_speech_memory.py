import tempfile
import unittest
from datetime import UTC
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

from chat_samples import START, minute_after_start
from folders import folder_at
from wyndis_ai.client.claude import Claude, ClaudeResponse
from wyndis_ai.journal.digest import DigestWriter
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.speech.memory import SpeechMemory


def _reply(text: str) -> ClaudeResponse:
    return ClaudeResponse(text, "claude-opus-5-5", "end_turn", 40, 0, 0, 25)


def _said(minute: int, text: str) -> SpeechEntry:
    return SpeechEntry(minute_after_start(minute), text)


class SpeechMemoryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.segments = Segments(folder_at(Path(temp.name) / "speech" / "demo"), SpeechEntry.parse)
        self.send_message = AsyncMock(return_value=_reply("SUMMARY"))
        claude = cast(Claude, SimpleNamespace(send_message=self.send_message))
        self.memory = SpeechMemory(DigestWriter(claude, lambda: ["DIGEST INSTRUCTIONS", "CHANNEL NOTES"], UTC))

    def closed_segment(self, *entries: SpeechEntry) -> Segment[SpeechEntry]:
        segment = self.segments.start_segment(START)
        segment.file.write_bytes(b"".join(entry.to_line() for entry in entries))
        return segment

    async def test_returns_the_digest_entry(self) -> None:
        segment = self.closed_segment(_said(1, "Welcome in."), _said(185, "That was the last game, good night."))
        self.send_message.return_value = _reply("The streamer said good night after the last game.")
        entry = "2026-12-19 19:01 to 22:05\nThe streamer said good night after the last game.\n"
        self.assertEqual(await self.memory.remember(segment), entry)

    async def test_asks_once_for_the_digest_of_the_speech_by_the_minute(self) -> None:
        await self.memory.remember(self.closed_segment(_said(1, "Welcome in."), _said(1, "We start with FACEIT.")))
        self.send_message.assert_awaited_once()
        sent = self.send_message.await_args_list[0].kwargs
        speech_block = '<speech date="2026-12-19">\n19:01 Welcome in. We start with FACEIT.\n</speech>'
        self.assertEqual(sent["system_blocks"], ["DIGEST INSTRUCTIONS", "CHANNEL NOTES"])
        self.assertEqual(sent["uncached_user_block"], f"{speech_block}\nWrite the digest of the speech above.")

    async def test_a_segment_without_speech_has_an_empty_entry_without_asking_the_model(self) -> None:
        self.assertEqual(await self.memory.remember(self.closed_segment()), "")
        self.send_message.assert_not_awaited()
