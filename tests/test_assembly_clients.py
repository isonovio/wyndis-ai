import os
import unittest
from unittest.mock import patch

from wyndis_ai.assembly.clients import open_clients

_TWITCH = {"TWITCH_CLIENT_ID": "test-client", "TWITCH_CLIENT_SECRET": "test-secret"}


class ClientsTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_a_client_that_is_asked_for_needs_its_credentials(self) -> None:
        with patch.dict(os.environ, _TWITCH, clear=True):
            async with open_clients() as clients:
                self.assertEqual(clients.twitch.client_id, "test-client")
                with self.assertRaisesRegex(ValueError, "DISCORD_WEBHOOK_URL"):
                    _ = clients.discord

    async def test_whoever_asks_for_twitch_gets_the_same_one_so_that_they_share_its_access_token(self) -> None:
        with patch.dict(os.environ, _TWITCH, clear=True):
            async with open_clients() as clients:
                self.assertIs(clients.twitch, clients.twitch)

    async def test_the_clients_share_one_http_client_which_is_closed_at_the_end(self) -> None:
        async with open_clients() as clients:
            self.assertIs(clients.web.http, clients.nightbot.http)
            self.assertFalse(clients.http.is_closed)
        self.assertTrue(clients.http.is_closed)
