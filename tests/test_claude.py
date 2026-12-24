import tempfile
import unittest
from collections.abc import Mapping, Sequence
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, patch

from anthropic import AnthropicError, AsyncAnthropic

from wyndis_ai.client.claude import Claude, ClaudeConfig, ClaudeError, ClaudeResponse

_CACHED = {"type": "ephemeral", "ttl": "1h"}


def _text(text: str) -> SimpleNamespace:
    return SimpleNamespace(type="text", text=text)


def _message(*content: SimpleNamespace, stop_reason: str = "end_turn", cache_read: int | None = 900) -> SimpleNamespace:
    usage = SimpleNamespace(
        input_tokens=40, cache_read_input_tokens=cache_read, cache_creation_input_tokens=None, output_tokens=25
    )
    return SimpleNamespace(content=list(content), model="claude-opus-5-5", stop_reason=stop_reason, usage=usage)


def _claude(create: AsyncMock) -> Claude:
    sdk = cast(AsyncAnthropic, SimpleNamespace(beta=SimpleNamespace(messages=SimpleNamespace(create=create))))
    return Claude(sdk, ClaudeConfig("claude-opus-5-5", "low"))


class ClaudeTests(unittest.IsolatedAsyncioTestCase):
    async def send(
        self, message: SimpleNamespace, cached_user_blocks: Sequence[str] = ("CACHED 1", "CACHED 2")
    ) -> tuple[ClaudeResponse, Mapping[str, Any]]:
        create = AsyncMock(return_value=message)
        response = await _claude(create).send_message(["SYSTEM 1", "SYSTEM 2"], list(cached_user_blocks), "UNCACHED")
        assert create.await_args
        return response, create.await_args.kwargs

    async def test_caches_system_blocks_and_user_blocks_up_to_the_last_of_each_for_an_hour(self) -> None:
        _, request = await self.send(_message(_text("hi")))
        self.assertEqual(
            request["system"],
            [{"type": "text", "text": "SYSTEM 1"}, {"type": "text", "text": "SYSTEM 2", "cache_control": _CACHED}],
        )
        user_blocks = [
            {"type": "text", "text": "CACHED 1"},
            {"type": "text", "text": "CACHED 2", "cache_control": _CACHED},
            {"type": "text", "text": "UNCACHED"},
        ]
        self.assertEqual(request["messages"], [{"role": "user", "content": user_blocks}])

    async def test_without_cached_user_blocks_the_uncached_block_is_the_only_user_block(self) -> None:
        _, request = await self.send(_message(_text("hi")), cached_user_blocks=[])
        self.assertEqual(request["messages"], [{"role": "user", "content": [{"type": "text", "text": "UNCACHED"}]}])

    async def test_sends_the_configured_model_and_effort_with_the_refusal_fallback(self) -> None:
        _, request = await self.send(_message(_text("hi")))
        self.assertEqual(request["model"], "claude-opus-5-5")
        self.assertEqual(request["output_config"], {"effort": "low"})
        self.assertEqual(request["fallbacks"], "default")
        self.assertEqual(request["betas"], ["server-side-fallback-2026-07-01"])

    async def test_a_reply_schema_is_sent_as_the_json_format_beside_the_effort(self) -> None:
        schema: dict[str, object] = {"type": "object", "properties": {}, "additionalProperties": False}
        create = AsyncMock(return_value=_message(_text("{}")))
        await _claude(create).send_message(["SYSTEM"], [], "UNCACHED", reply_schema=schema)
        assert create.await_args
        expected = {"effort": "low", "format": {"type": "json_schema", "schema": schema}}
        self.assertEqual(create.await_args.kwargs["output_config"], expected)

    async def test_refreshing_the_cache_sends_the_same_cached_blocks_and_asks_for_no_output(self) -> None:
        _, sent = await self.send(_message(_text("hi")))
        create = AsyncMock(return_value=_message(stop_reason="max_tokens"))
        response = await _claude(create).refresh_cache(["SYSTEM 1", "SYSTEM 2"], ["CACHED 1", "CACHED 2"])
        assert create.await_args
        refreshed = create.await_args.kwargs
        self.assertEqual(refreshed["max_tokens"], 0)
        self.assertEqual(refreshed["messages"][0]["content"], sent["messages"][0]["content"][:2])
        for name in ("model", "system", "output_config", "betas", "fallbacks"):
            self.assertEqual(refreshed[name], sent[name])
        self.assertEqual((response.text, response.cache_read_tokens), ("", 900))

    async def test_response_joins_text_blocks_and_reports_token_usage(self) -> None:
        thinking = SimpleNamespace(type="thinking", thinking="")
        response, _ = await self.send(_message(thinking, _text("Mir"), _text("age")))
        self.assertEqual(response, ClaudeResponse("Mirage", "claude-opus-5-5", "end_turn", 40, 900, 0, 25))

    async def test_a_refusal_gives_an_empty_text(self) -> None:
        response, _ = await self.send(_message(stop_reason="refusal", cache_read=None))
        self.assertEqual((response.text, response.stop_reason, response.cache_read_tokens), ("", "refusal", 0))

    async def test_sdk_errors_and_missing_credentials_become_claude_errors(self) -> None:
        for sdk_error in (AnthropicError("overloaded"), TypeError("Could not resolve authentication method")):
            with self.subTest(sdk_error=sdk_error), self.assertRaisesRegex(ClaudeError, str(sdk_error)):
                await _claude(AsyncMock(side_effect=sdk_error)).send_message([], [], "UNCACHED")

    async def test_from_environment_reports_a_credentials_folder_without_a_profile(self) -> None:
        with tempfile.TemporaryDirectory() as empty_folder:
            with patch.dict("os.environ", {"ANTHROPIC_CONFIG_DIR": empty_folder}, clear=True):
                with self.assertRaises(ClaudeError):
                    Claude.from_environment(ClaudeConfig("claude-opus-5-5"))
