from dataclasses import dataclass
from datetime import timedelta
from typing import Literal, Self

from anthropic import AnthropicError, AsyncAnthropic
from anthropic.types.beta import BetaCacheControlEphemeralParam, BetaMessage, BetaOutputConfigParam, BetaTextBlockParam

type _Effort = Literal["low", "medium", "high", "xhigh", "max"]

_REFUSAL_FALLBACK_BETA = "server-side-fallback-2026-07-01"
_MAX_TOKENS = 4096
_CACHED_FOR_AN_HOUR = BetaCacheControlEphemeralParam(type="ephemeral", ttl="1h")

CACHE_LIFETIME = timedelta(hours=1)


class ClaudeError(Exception):
    pass


@dataclass(frozen=True)
class ClaudeConfig:
    model: str = "claude-opus-5-5"
    effort: _Effort = "low"


@dataclass(frozen=True)
class ClaudeResponse:
    text: str
    model: str
    stop_reason: str | None
    uncached_input_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    output_tokens: int


def _text_blocks_cached_up_to_the_last(texts: list[str]) -> list[BetaTextBlockParam]:
    blocks = [BetaTextBlockParam(type="text", text=text) for text in texts]
    if blocks:
        blocks[-1]["cache_control"] = _CACHED_FOR_AN_HOUR
    return blocks


def _output_config(effort: _Effort, reply_schema: dict[str, object] | None) -> BetaOutputConfigParam:
    if reply_schema is None:
        return {"effort": effort}
    return {"effort": effort, "format": {"type": "json_schema", "schema": reply_schema}}


def _response_from(message: BetaMessage) -> ClaudeResponse:
    return ClaudeResponse(
        text="".join(block.text for block in message.content if block.type == "text"),
        model=message.model,
        stop_reason=message.stop_reason,
        uncached_input_tokens=message.usage.input_tokens,
        cache_read_tokens=message.usage.cache_read_input_tokens or 0,
        cache_write_tokens=message.usage.cache_creation_input_tokens or 0,
        output_tokens=message.usage.output_tokens,
    )


@dataclass(frozen=True)
class Claude:
    sdk: AsyncAnthropic
    config: ClaudeConfig

    @classmethod
    def from_environment(cls, config: ClaudeConfig) -> Self:
        try:
            return cls(AsyncAnthropic(), config)
        except AnthropicError as error:
            raise ClaudeError(str(error)) from error

    async def send_message(
        self,
        system_blocks: list[str],
        cached_user_blocks: list[str],
        uncached_user_block: str,
        reply_schema: dict[str, object] | None = None,
    ) -> ClaudeResponse:
        """
        system:
            {system block}
            …
            {last system block}  ← cache_control 1h
        user:
            {cached user block}
            …
            {last cached user block}  ← cache_control 1h
            {uncached user block}
        """
        cached = _text_blocks_cached_up_to_the_last(cached_user_blocks)
        uncached = BetaTextBlockParam(type="text", text=uncached_user_block)
        return await self._send(system_blocks, [*cached, uncached], _MAX_TOKENS, reply_schema)

    async def refresh_cache(self, system_blocks: list[str], cached_user_blocks: list[str]) -> ClaudeResponse:
        """Restarts the hour of blocks that an earlier message cached, without generating a reply."""
        return await self._send(system_blocks, _text_blocks_cached_up_to_the_last(cached_user_blocks), max_tokens=0)

    async def _send(
        self,
        system_blocks: list[str],
        user_blocks: list[BetaTextBlockParam],
        max_tokens: int,
        reply_schema: dict[str, object] | None = None,
    ) -> ClaudeResponse:
        try:
            message = await self.sdk.beta.messages.create(
                model=self.config.model,
                max_tokens=max_tokens,
                output_config=_output_config(self.config.effort, reply_schema),
                betas=[_REFUSAL_FALLBACK_BETA],
                fallbacks="default",
                system=_text_blocks_cached_up_to_the_last(system_blocks),
                messages=[{"role": "user", "content": user_blocks}],
            )
        except (AnthropicError, TypeError) as error:  # TypeError is how the SDK reports missing credentials
            raise ClaudeError(str(error)) from error
        return _response_from(message)
