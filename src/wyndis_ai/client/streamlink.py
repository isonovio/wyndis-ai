import sys

import msgspec

from wyndis_ai.client.process import read_child_process_output

_COMMAND = [sys.executable, "-m", "streamlink", "--no-config", "--json"]
_NOT_STREAMING = "No playable streams found"


class StreamlinkError(Exception):
    pass


class _Result(msgspec.Struct):
    error: str | None = None


async def is_streaming(channel_url: str) -> bool:
    output = await read_child_process_output(*_COMMAND, channel_url)
    try:
        result = msgspec.json.decode(output, type=_Result)
    except msgspec.DecodeError as error:
        raise StreamlinkError(f"unreadable output: {error}") from error
    if result.error is None:
        return True
    if result.error.startswith(_NOT_STREAMING):
        return False
    raise StreamlinkError(result.error)
