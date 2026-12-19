import sys
import unittest
from unittest.mock import AsyncMock, patch

from wyndis_ai.client.streamlink import StreamlinkError, is_streaming

_URL = "https://www.twitch.tv/alice"


class IsStreamingTests(unittest.IsolatedAsyncioTestCase):
    async def is_streaming_given(self, output: bytes) -> bool:
        with patch("wyndis_ai.client.streamlink.read_child_process_output", AsyncMock(return_value=output)) as read:
            result = await is_streaming(_URL)
        read.assert_awaited_once_with(sys.executable, "-m", "streamlink", "--no-config", "--json", _URL)
        return result

    async def test_a_channel_with_streams_is_streaming(self) -> None:
        self.assertTrue(await self.is_streaming_given(b'{"plugin": "twitch", "metadata": {}, "streams": {}}'))

    async def test_a_channel_without_playable_streams_is_not_streaming(self) -> None:
        offline = b'{"error": "No playable streams found on this URL: https://www.twitch.tv/alice"}'
        self.assertFalse(await self.is_streaming_given(offline))

    async def test_any_other_error_is_raised(self) -> None:
        with self.assertRaisesRegex(StreamlinkError, "Unable to open URL"):
            await self.is_streaming_given(b'{"error": "Unable to open URL: https://gql.twitch.tv/gql"}')

    async def test_unreadable_output_is_raised(self) -> None:
        with self.assertRaisesRegex(StreamlinkError, "unreadable output"):
            await self.is_streaming_given(b"")
