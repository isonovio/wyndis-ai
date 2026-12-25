import asyncio
from datetime import UTC, datetime, tzinfo
from typing import Annotated

import typer

from wyndis_ai.answer.prompt import Prompt, Question
from wyndis_ai.assembly.answer import community_prompt_composer
from wyndis_ai.assembly.clients import open_clients
from wyndis_ai.assembly.sources import web_mirror_service
from wyndis_ai.cli.failures import a_failure_ends_the_command
from wyndis_ai.cli.options import ConfigFile
from wyndis_ai.client.claude import ClaudeError, ClaudeResponse
from wyndis_ai.config import Config, load_config
from wyndis_ai.core.community import Community
from wyndis_ai.core.twitch_user import TwitchUser
from wyndis_ai.streams.watch import StreamState


def replay(
    question: Annotated[str, typer.Argument(help="Question to ask")],
    config_file: ConfigFile,
    channel_name: Annotated[str, typer.Option("--channel", help="Channel name from the configuration")],
    at: Annotated[str | None, typer.Option(help="ISO 8601 moment, channel-local; default now")] = None,
    asker: Annotated[str, typer.Option(help="Name shown as the asker")] = "replay",
    asker_id: Annotated[str, typer.Option(help="Twitch ID of the asker, to find their notes")] = "",
    send: Annotated[bool, typer.Option("--send", help="Send the prompt to the model and print its answer")] = False,
) -> None:
    """Print the prompt this question would produce at a moment."""
    with a_failure_ends_the_command(OSError, ValueError, ClaudeError):
        config = load_config(config_file)
        community, channel = config.channel(channel_name)
        user = TwitchUser(asker_id, asker.lower(), asker)
        asked = Question(channel, user, question, _parse_moment(at, community.zone_info))
        asyncio.run(_fetch_missing_web_pages(config, community))
        stream_states: dict[str, StreamState] = {one.name: "unknown" for one in community.channels}
        prompt = community_prompt_composer(config, community).compose(asked, stream_states)
        typer.echo(_format_prompt(prompt))
        if send:
            typer.echo(_format_claude_response(asyncio.run(_send_to_claude(config, prompt))))


def _parse_moment(text: str | None, timezone_without_offset: tzinfo) -> datetime:
    if text is None:
        return datetime.now(UTC)
    moment = datetime.fromisoformat(text)
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone_without_offset)


async def _fetch_missing_web_pages(config: Config, community: Community) -> None:
    async with open_clients() as clients:
        await web_mirror_service(config, [community], clients.web).fetch_missing()


def _format_blocks(title: str, blocks: list[str]) -> list[str]:
    return [f"=== {title} {number}/{len(blocks)}\n{block}" for number, block in enumerate(blocks, 1)]


def _format_prompt(prompt: Prompt) -> str:
    system = _format_blocks("system", prompt.system_blocks)
    context = _format_blocks("context", prompt.context_blocks)
    return "\n".join([*system, *context, f"=== question\n{prompt.question_block}"])


def _format_claude_response(response: ClaudeResponse) -> str:
    usage = (
        f"model={response.model} stop_reason={response.stop_reason} "
        f"uncached_input={response.uncached_input_tokens} cache_read={response.cache_read_tokens} "
        f"cache_write={response.cache_write_tokens} output={response.output_tokens}"
    )
    return f"=== answer\n{response.text}\n=== usage\n{usage}"


async def _send_to_claude(config: Config, prompt: Prompt) -> ClaudeResponse:
    async with open_clients() as clients:
        return await clients.claude(config.answer.claude).send_message(
            system_blocks=prompt.system_blocks,
            cached_user_blocks=prompt.context_blocks,
            uncached_user_block=prompt.question_block,
        )
