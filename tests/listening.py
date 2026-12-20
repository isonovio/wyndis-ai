import asyncio
import socket


def unused_port() -> int:
    with socket.socket(socket.AF_INET6) as listener:
        listener.bind(("::", 0))
        return listener.getsockname()[1]


async def is_listening(port: int) -> bool:
    try:
        _, writer = await asyncio.open_connection("::1", port)
    except OSError:
        return False
    writer.close()
    await writer.wait_closed()
    return True


async def wait_until_listening(port: int) -> None:
    async with asyncio.timeout(10):
        while not await is_listening(port):
            await asyncio.sleep(0.01)
