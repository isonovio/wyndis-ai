import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from wyndis_ai.client.chat_downloader import download_chat


class DownloadChatTests(unittest.IsolatedAsyncioTestCase):
    async def test_appends_every_message_group_to_the_output_file(self) -> None:
        with patch("wyndis_ai.client.chat_downloader.run_child_process", AsyncMock(return_value=0)) as run:
            exit_code = await download_chat("https://www.twitch.tv/alice", Path("/data/alice/chat.jsonl"))
        self.assertEqual(exit_code, 0)
        run.assert_awaited_once_with(
            sys.executable,
            "-m",
            "chat_downloader",
            "--overwrite=false",
            "--message_groups=all",
            "--quiet",
            "https://www.twitch.tv/alice",
            "--output=/data/alice/chat.jsonl",
        )
