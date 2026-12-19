import sys
from pathlib import Path

from wyndis_ai.client.process import run_child_process

_COMMAND = [sys.executable, "-m", "chat_downloader", "--overwrite=false", "--message_groups=all", "--quiet"]


async def download_chat(channel_url: str, output_file: Path) -> int:
    return await run_child_process(*_COMMAND, channel_url, f"--output={output_file}")
