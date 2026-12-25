import asyncio
import logging
import os
import shutil
import signal
import tempfile
import unittest
from collections.abc import Callable, Coroutine
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, patch

import httpx2
import msgspec
from obstore.store import MemoryStore

from chat_samples import VIEWER1, VIEWER9, chat_line
from config_samples import write_config
from listening import is_listening, unused_port, wait_until_listening
from wyndis_ai.alerts.config import AlertsConfig
from wyndis_ai.answer.config import AnswerConfig
from wyndis_ai.answer.service import AnswerService
from wyndis_ai.client.claude import ClaudeConfig, ClaudeResponse
from wyndis_ai.client.claude_cache import CacheKeeper
from wyndis_ai.client.object_storage import ObjectStorage, ObjectStorageError
from wyndis_ai.client.twitch import Stream
from wyndis_ai.config import Config
from wyndis_ai.core.community import Channel, Community
from wyndis_ai.journal.config import JournalConfig
from wyndis_ai.journal.consolidation import Consolidator
from wyndis_ai.journal.segments import Segment, Segments
from wyndis_ai.notes.config import NotesConfig
from wyndis_ai.records.chat import ChatEntry, ChatMessage, parse_chat_line
from wyndis_ai.records.speech import SpeechEntry
from wyndis_ai.server.http import ServerConfig
from wyndis_ai.sources.web_mirror import WebMirror
from wyndis_ai.state.backup.config import BackupConfig
from wyndis_ai.state.folder import State
from wyndis_ai.state.retention.config import RetentionConfig
from wyndis_ai.supervisor import load_or_restore_config, run_service

_RESPONSE_URL = "https://api.nightbot.tv/1/channel/send/TOKEN"
_ARCHIVE = "https://archive.example/summary.txt"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_PROMPT_FILES = ["chat-digest.md", "friends.md", "instructions.md", "notes.md", "speech-digest.md"]
_CAROL = Channel("carol", "https://www.twitch.tv/carol_tv")
_OTHERS = Community("others", [_CAROL], ["friends.md"])
_KEEP_CONSOLIDATING = Consolidator[ChatMessage].keep_consolidating


def _claude_without_credentials(config: ClaudeConfig) -> SimpleNamespace:
    return SimpleNamespace(config=config)


def _transcriber_without_credentials(http: httpx2.AsyncClient) -> SimpleNamespace:
    return SimpleNamespace(http=http)


class RunServiceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = State(Path(temp.name) / "state")
        self.state.root.mkdir()
        for name in _PROMPT_FILES:
            self.state.file_of(name).write_text(name, "utf-8")
        self.channels = [
            Channel("alice", "https://www.twitch.tv/alice_tv"),
            Channel("bob", "https://www.twitch.tv/bob_tv"),
        ]
        self.config = Config(
            communities=[Community("friends", self.channels, ["friends.md"])],
            chat=JournalConfig("chat-digest.md"),
            speech=JournalConfig("speech-digest.md"),
            notes=NotesConfig("notes.md"),
            answer=AnswerConfig("instructions.md"),
            server=ServerConfig(unused_port()),
            state=self.state,
        )
        self.storage = ObjectStorage(MemoryStore())
        self.started: list[str] = []
        self.asked: list[tuple[object, ...]] = []
        self.streams: dict[str, Stream] = {}
        self.replace("wyndis_ai.client.claude.Claude.from_environment", _claude_without_credentials)
        self.replace(
            "wyndis_ai.client.cloudflare_whisper.CloudflareWhisper.from_environment", _transcriber_without_credentials
        )
        self.replace("wyndis_ai.client.twitch.Twitch.from_environment", self.twitch_without_credentials)
        self.replace("wyndis_ai.chat.capture.ChatCapture.keep_downloading", self.run_forever_as("chat"))
        self.replace("wyndis_ai.speech.capture.SpeechCapture.keep_capturing", self.run_forever_as("speech"))
        self.replace(
            "wyndis_ai.journal.consolidation.Consolidator.keep_consolidating", self.run_forever_as("consolidation")
        )

        async def note_the_question(service: AnswerService, *asked: object) -> None:
            self.asked.append((service.community.name, *asked))

        self.replace("wyndis_ai.answer.service.AnswerService.answer", note_the_question)

    def twitch_without_credentials(self, _: httpx2.AsyncClient) -> SimpleNamespace:
        async def live_stream(login: str) -> Stream | None:
            return self.streams.get(login)

        return SimpleNamespace(live_stream=live_stream)

    def replace(self, target: str, replacement: object) -> None:
        patcher = patch(target, replacement)
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_forever_as(self, name: str) -> Callable[[object], Coroutine[None, None, None]]:
        async def run_forever(_: object) -> None:
            self.started.append(name)
            await asyncio.Event().wait()

        return run_forever

    def back_up_every(self, minutes: float) -> None:
        self.config = replace(self.config, backup=BackupConfig(minutes))
        self.replace("wyndis_ai.client.object_storage.ObjectStorage.from_environment", lambda: self.storage)

    def write(self, path: str) -> None:
        file = self.state.file_of(path)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(b"one\n")

    def paths(self) -> list[str]:
        return [path for path in self.state.paths() if path not in _PROMPT_FILES]

    async def stored_paths(self) -> list[str]:
        return sorted(key for key in await self.storage.list_keys() if key not in _PROMPT_FILES)

    def add_others(self) -> None:
        self.config = replace(self.config, communities=[*self.config.communities, _OTHERS])

    async def start(self) -> asyncio.Task[None]:
        service = asyncio.create_task(run_service(self.config))
        await wait_until_listening(self.config.server.port)
        return service

    async def test_runs_both_captures_and_consolidation_for_every_channel_and_answers_over_http(self) -> None:
        self.add_others()
        service = await self.start()
        question = {
            "twitch_channel": "bob_tv",
            "asker": msgspec.to_builtins(VIEWER9),
            "question": "hi?",
            "response_url": _RESPONSE_URL,
        }
        async with httpx2.AsyncClient() as http:
            response = await http.post(f"http://[::1]:{self.config.server.port}/ask", json=question)
        self.assertEqual(response.status_code, 202)
        self.assertEqual(self.asked, [("friends", self.channels[1], VIEWER9, "hi?", _RESPONSE_URL)])
        self.assertEqual(sorted(self.started), ["chat"] * 3 + ["consolidation"] * 6 + ["speech"] * 3)
        service.cancel()
        await asyncio.gather(service, return_exceptions=True)

    def consolidate_while_only_bob_is_live(self) -> None:
        self.streams = {"bob_tv": Stream("road to level 10", "Counter-Strike", datetime.now(UTC))}
        self.replace("wyndis_ai.journal.consolidation.Consolidator.keep_consolidating", _KEEP_CONSOLIDATING)

    async def test_a_community_s_prompt_is_kept_cached_while_one_of_its_channels_is_live(self) -> None:
        self.add_others()
        keepers: list[CacheKeeper] = []

        async def note_the_keeper(keeper: CacheKeeper) -> None:
            keepers.append(keeper)
            await asyncio.Event().wait()

        self.consolidate_while_only_bob_is_live()
        self.replace("wyndis_ai.client.claude_cache.CacheKeeper.keep_refreshing", note_the_keeper)
        service = await self.start()
        self.assertEqual({keeper.name: keeper.is_wanted() for keeper in keepers}, {"friends": True, "others": False})
        service.cancel()
        await asyncio.gather(service, return_exceptions=True)

    def quiet_chat_of(self, community: str, channel: Channel) -> Segments[ChatEntry]:
        segments = Segments(self.state.folder(f"chat/{community}/{channel.name}"), parse_chat_line)
        an_hour_ago = (datetime.now(UTC) - timedelta(hours=1) - _EPOCH) // timedelta(microseconds=1)
        message = ChatMessage(an_hour_ago, VIEWER1, "13-9 gg", "message-1")
        segments.start_segment(datetime.now(UTC) - timedelta(hours=2)).file.write_bytes(chat_line(message))
        return segments

    async def test_a_channel_s_quiet_chat_is_closed_only_while_its_whole_community_is_offline(self) -> None:
        self.add_others()
        alice, bob = (self.quiet_chat_of("friends", channel) for channel in self.channels)
        carol = self.quiet_chat_of("others", _CAROL)
        self.config = replace(self.config, chat=replace(self.config.chat, minutes_between_checks=0.0001))
        remembered: list[Segment[ChatEntry]] = []

        async def remember(_: object, segment: Segment[ChatEntry]) -> str:
            remembered.append(segment)
            return ""

        self.replace("wyndis_ai.chat.memory.ChatMemory.remember", remember)
        self.consolidate_while_only_bob_is_live()
        service = await self.start()
        async with asyncio.timeout(10):
            while not remembered:
                await asyncio.sleep(0.01)
        await asyncio.sleep(0.1)
        now = datetime.now(UTC)
        self.assertEqual([len(segments.before(now)) for segments in (alice, bob, carol)], [1, 1, 2])
        self.assertEqual({segment.file.parent.parent.name for segment in remembered}, {"carol"})
        service.cancel()
        await asyncio.gather(service, return_exceptions=True)

    async def test_a_fact_told_in_two_channels_of_a_community_is_shown_to_the_second_one(self) -> None:
        self.config = replace(self.config, chat=replace(self.config.chat, minutes_between_checks=0.0001))
        now = datetime.now(UTC)
        alice, bob = (self.quiet_chat_of("friends", channel) for channel in self.channels)
        first_told, _ = (segments.before(now)[0].entries(now)[0].at for segments in (alice, bob))
        said_at = f"{first_told:%Y-%m-%d %H:%M}"
        fact = {"viewer": "Viewer1", "time": said_at, "statement": "comes from Peru"}
        requests: list[str] = []

        async def reply(uncached_user_block: str, reply_schema: object = None, **_: object) -> ClaudeResponse:
            await asyncio.sleep(0.01)
            if reply_schema is None:
                return ClaudeResponse("NOTHING", "stand-in", "end_turn", 0, 0, 0, 0)
            requests.append(uncached_user_block)
            statements = [] if "comes from Peru" in uncached_user_block else [fact]
            text = msgspec.json.encode({"statements": statements}).decode()
            return ClaudeResponse(text, "stand-in", "end_turn", 0, 0, 0, 0)

        def claude_that_replies(config: ClaudeConfig) -> SimpleNamespace:
            return SimpleNamespace(config=config, send_message=reply)

        self.replace("wyndis_ai.client.claude.Claude.from_environment", claude_that_replies)
        self.replace("wyndis_ai.journal.consolidation.Consolidator.keep_consolidating", _KEEP_CONSOLIDATING)
        service = await self.start()
        async with asyncio.timeout(10):
            while len(requests) < 2:
                await asyncio.sleep(0.01)
        await asyncio.sleep(0.1)
        (path,) = [path for path in self.paths() if path.startswith("notes/")]
        self.assertTrue(path.startswith("notes/friends/viewers/viewer1-"), path)
        self.assertEqual(self.state.file_of(path).read_text("utf-8"), f"{said_at} comes from Peru\n")
        service.cancel()
        await asyncio.gather(service, return_exceptions=True)

    def quiet_speech_of(self, community: str, channel: Channel) -> Segments[SpeechEntry]:
        segments = Segments(self.state.folder(f"speech/{community}/{channel.name}"), SpeechEntry.parse)
        entry = SpeechEntry(datetime.now(UTC) - timedelta(hours=1), "That was the last game, good night.")
        segments.start_segment(datetime.now(UTC) - timedelta(hours=2)).file.write_bytes(entry.to_line())
        return segments

    async def test_a_channel_s_quiet_speech_is_digested_only_while_its_whole_community_is_offline(self) -> None:
        self.add_others()
        alice, bob = (self.quiet_speech_of("friends", channel) for channel in self.channels)
        carol = self.quiet_speech_of("others", _CAROL)
        self.config = replace(self.config, speech=replace(self.config.speech, minutes_between_checks=0.0001))
        send_message = AsyncMock(return_value=ClaudeResponse("Said good night.", "stand-in", "end_turn", 0, 0, 0, 0))

        def claude_that_replies(config: ClaudeConfig) -> SimpleNamespace:
            return SimpleNamespace(config=config, send_message=send_message)

        self.replace("wyndis_ai.client.claude.Claude.from_environment", claude_that_replies)
        self.consolidate_while_only_bob_is_live()
        service = await self.start()
        async with asyncio.timeout(10):
            while not carol.digest_entries():
                await asyncio.sleep(0.01)
        await asyncio.sleep(0.1)
        now = datetime.now(UTC)
        self.assertEqual([len(segments.before(now)) for segments in (alice, bob, carol)], [1, 1, 2])
        self.assertEqual(carol.digest_entries()[0].splitlines()[1:], ["Said good night."])
        send_message.assert_awaited_once()
        this_channel = "This is the channel twitch.tv/carol_tv. Its local time is UTC."
        system_blocks = send_message.await_args_list[0].kwargs["system_blocks"]
        self.assertEqual(system_blocks, ["speech-digest.md", "friends.md", this_channel])
        service.cancel()
        await asyncio.gather(service, return_exceptions=True)

    async def test_a_termination_signal_stops_everything_and_returns(self) -> None:
        service = await self.start()
        os.kill(os.getpid(), signal.SIGTERM)
        async with asyncio.timeout(10):
            await service
        self.assertFalse(await is_listening(self.config.server.port))

    async def test_with_web_pages_among_the_sources_it_mirrors_each_one_once_at_the_start(self) -> None:
        self.add_others()
        communities = [replace(one, reference_files=[_ARCHIVE]) for one in self.config.communities]
        self.config = replace(self.config, communities=communities)
        fetch_text = AsyncMock(return_value="2026-12-19 Alpha 2-1 Beta\n")
        self.replace("wyndis_ai.client.web.Web.fetch_text", fetch_text)
        service = await self.start()
        async with asyncio.timeout(10):
            while WebMirror(self.state.folder("web-mirror")).read(_ARCHIVE) != "2026-12-19 Alpha 2-1 Beta":
                await asyncio.sleep(0.01)
        fetch_text.assert_awaited_once_with(_ARCHIVE)
        mirrored = [self.state.file_of(path).parent for path in self.paths()]
        self.assertEqual(mirrored, [self.state.root / "web-mirror"])
        service.cancel()
        await asyncio.gather(service, return_exceptions=True)

    async def test_with_retention_it_deletes_old_chat_speech_and_answers_from_the_disk_and_the_backup(self) -> None:
        self.back_up_every(minutes=60)
        self.config = replace(self.config, retention=RetentionConfig(days=30))
        today = datetime.now(UTC)
        long_ago, lately = today - timedelta(days=60), today - timedelta(days=31)
        folders = [f"{source}/friends/{name}" for source in ("chat", "speech") for name in ("alice", "bob")]
        for folder in folders:
            segments = Segments(self.state.folder(folder), SpeechEntry.parse)
            old = segments.start_segment(long_ago)
            segments.start_segment(lately)
            segments.record_digest_of(old, "They won.")
        self.write(f"answers/{long_ago.date()}.jsonl")
        self.write(f"answers/{today.date()}.jsonl")
        for path in self.state.paths():
            await self.storage.upload_file(self.state.file_of(path), path)
        service = await self.start()
        os.kill(os.getpid(), signal.SIGTERM)
        async with asyncio.timeout(10):
            await service
        kept = [f"answers/{today.date()}.jsonl"]
        for folder in folders:
            kept += [f"{folder}/digest.md", f"{folder}/digested-until.txt"]
            kept.append(f"{folder}/segments/{lately:%Y%m%dT%H%M%SZ}.jsonl")
        self.assertEqual(self.paths(), sorted(kept))
        self.assertEqual(await self.stored_paths(), sorted(kept))

    async def test_with_a_backup_it_restores_before_capturing_and_uploads_after_stopping(self) -> None:
        self.back_up_every(minutes=60)
        self.write("chat/alice/20261201T000000Z.jsonl")
        segment = self.state.file_of("chat/alice/20261201T000000Z.jsonl")
        await self.storage.upload_file(segment, "chat/alice/earlier.jsonl")
        restored_when_capture_started: list[bool] = []

        async def capture(_: object) -> None:
            restored_when_capture_started.append(self.state.file_of("chat/alice/earlier.jsonl").exists())
            await asyncio.Event().wait()

        self.replace("wyndis_ai.chat.capture.ChatCapture.keep_downloading", capture)
        service = await self.start()
        self.assertEqual(restored_when_capture_started, [True, True])
        self.assertEqual(await self.stored_paths(), ["chat/alice/earlier.jsonl"])
        os.kill(os.getpid(), signal.SIGTERM)
        async with asyncio.timeout(10):
            await service
        self.assertEqual(await self.stored_paths(), ["chat/alice/20261201T000000Z.jsonl", "chat/alice/earlier.jsonl"])

    async def test_with_a_backup_that_cannot_be_listed_a_disk_never_synced_starts_nothing(self) -> None:
        self.back_up_every(minutes=60)
        unreachable = AsyncMock(side_effect=ObjectStorageError("connection refused"))
        self.replace("wyndis_ai.client.object_storage.ObjectStorage.list_keys", unreachable)
        with self.assertRaisesRegex(ObjectStorageError, "never synced with the backup.*connection refused"):
            await run_service(self.config)
        self.assertEqual(self.started, [])
        self.assertFalse(await is_listening(self.config.server.port))
        self.assertEqual([file.name for file in self.state.root.parent.iterdir()], ["state"])
        self.assertEqual(self.state.paths(), _PROMPT_FILES)

    def alert_on_discord(self) -> AsyncMock:
        post = AsyncMock()
        self.config = replace(self.config, alerts=AlertsConfig())

        def webhook_without_an_address(_: httpx2.AsyncClient) -> SimpleNamespace:
            return SimpleNamespace(post=post)

        self.replace("wyndis_ai.client.discord.DiscordWebhook.from_environment", webhook_without_an_address)
        return post

    async def test_with_alerts_it_posts_that_it_started_and_at_the_end_what_was_logged_since(self) -> None:
        post = self.alert_on_discord()
        service = await self.start()
        async with asyncio.timeout(10):
            while not post.await_count:
                await asyncio.sleep(0.01)
        logging.getLogger("a_library").warning("connection lost")
        os.kill(os.getpid(), signal.SIGTERM)
        async with asyncio.timeout(10):
            await service
        started, warning = [call.args[0] for call in post.await_args_list]
        self.assertTrue(started.startswith("started ("), started)
        self.assertTrue(warning.startswith("WARNING a_library connection lost ("), warning)

    async def test_with_alerts_a_refusal_to_start_is_posted(self) -> None:
        self.back_up_every(minutes=60)
        unreachable = AsyncMock(side_effect=ObjectStorageError("connection refused"))
        self.replace("wyndis_ai.client.object_storage.ObjectStorage.list_keys", unreachable)
        post = self.alert_on_discord()
        with self.assertRaises(ObjectStorageError):
            await run_service(self.config)
        (alert,) = [call.args[0] for call in post.await_args_list]
        self.assertRegex(alert, r"^stopped by ObjectStorageError\(.*connection refused")

    async def test_with_a_backup_it_uploads_on_a_timer_while_running(self) -> None:
        self.back_up_every(minutes=0.0001)
        service = await self.start()
        self.write("answers/2026-12-19.jsonl")
        async with asyncio.timeout(10):
            while await self.stored_paths() != ["answers/2026-12-19.jsonl"]:
                await asyncio.sleep(0.01)
        service.cancel()
        await asyncio.gather(service, return_exceptions=True)


class LoadOrRestoreConfigTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.state = State(Path(temp.name).resolve() / "state")
        self.config_file = write_config(self.state.root)
        self.storage = ObjectStorage(MemoryStore())
        patcher = patch("wyndis_ai.client.object_storage.ObjectStorage.from_environment", lambda: self.storage)
        patcher.start()
        self.addCleanup(patcher.stop)

    async def back_up(self) -> list[str]:
        paths = self.state.paths()
        for path in paths:
            await self.storage.upload_file(self.state.file_of(path), path)
        return paths

    async def test_a_disk_with_a_config_loads_it_without_the_backup(self) -> None:
        self.storage = ObjectStorage(cast(MemoryStore, None))
        config = await load_or_restore_config(self.config_file)
        self.assertEqual((config.communities[0].name, config.state), ("friends", self.state))

    async def test_an_empty_disk_gets_the_whole_state_back_first(self) -> None:
        backed_up = await self.back_up()
        shutil.rmtree(self.state.root)
        with self.assertLogs("wyndis_ai.supervisor", "WARNING"):
            config = await load_or_restore_config(self.config_file)
        self.assertEqual(config.communities[0].name, "friends")
        self.assertEqual(self.state.paths(), backed_up)

    async def test_a_disk_on_which_a_restore_broke_off_after_the_config_gets_the_rest(self) -> None:
        backed_up = await self.back_up()
        for path in ("instructions.md", "notes.md"):
            self.state.file_of(path).unlink()
        with self.assertLogs("wyndis_ai.supervisor", "WARNING") as logs:
            await load_or_restore_config(self.config_file)
        self.assertIn("notes.md, instructions.md", logs.output[0])
        self.assertEqual(self.state.paths(), backed_up)

    async def test_without_a_config_in_the_backup_either_it_is_an_error(self) -> None:
        self.config_file.unlink()
        with self.assertLogs("wyndis_ai.supervisor", "WARNING"), self.assertRaises(FileNotFoundError):
            await load_or_restore_config(self.config_file)
