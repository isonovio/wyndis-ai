import asyncio
import logging
from dataclasses import dataclass
from typing import Annotated, Any, cast

import msgspec
from hypercorn.asyncio import serve  # pyright: ignore[reportUnknownVariableType]
from hypercorn.config import Config as HypercornConfig
from starlette.applications import Starlette
from starlette.routing import Route

_Port = Annotated[int, msgspec.Meta(gt=0, lt=65536)]


@dataclass(frozen=True)
class ServerConfig:
    port: _Port = 8080


def create_app(routes: list[Route]) -> Starlette:
    return Starlette(routes=routes)


async def _never() -> None:
    await asyncio.Event().wait()


async def keep_serving(app: Starlette, port: int) -> None:
    hypercorn_config = HypercornConfig()
    hypercorn_config.bind = [f"[::]:{port}"]
    hypercorn_config.errorlog = logging.getLogger("hypercorn")
    # Given any trigger, Hypercorn leaves the signal handlers alone; cancelling this stops it just as gracefully.
    await serve(cast(Any, app), hypercorn_config, shutdown_trigger=_never)
