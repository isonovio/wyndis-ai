import logging
from pathlib import Path

from wyndis_ai.client.claude import Claude, ClaudeError
from wyndis_ai.journal.consolidation import NotRememberedYet

_LOG = logging.getLogger(__name__)


async def ask_about_segment(
    claude: Claude,
    segment_file: Path,
    system_blocks: list[str],
    request: str,
    reply_schema: dict[str, object] | None = None,
) -> str:
    """Claude's reply, used as it is even when it was cut off; a failed request raises `NotRememberedYet`."""
    try:
        response = await claude.send_message(
            system_blocks=system_blocks, cached_user_blocks=[], uncached_user_block=request, reply_schema=reply_schema
        )
    except ClaudeError as error:
        raise NotRememberedYet(str(error)) from error
    if response.stop_reason != "end_turn":
        _LOG.warning("%s: a reply ended with %s", segment_file, response.stop_reason)
    return response.text
