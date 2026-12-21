import asyncio
import unittest

import httpx2
from starlette.background import BackgroundTask
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from listening import is_listening, unused_port, wait_until_listening
from wyndis_ai.server.http import create_app, keep_serving


class KeepServingTests(unittest.IsolatedAsyncioTestCase):
    async def test_serves_until_cancelled_and_then_finishes_the_work_in_progress(self) -> None:
        finished: list[str] = []

        async def work_slowly() -> None:
            await asyncio.sleep(0.2)
            finished.append("work")

        async def accept(request: Request) -> Response:
            return Response(status_code=202, background=BackgroundTask(work_slowly))

        port = unused_port()
        serving = asyncio.create_task(keep_serving(create_app([Route("/work", accept, methods=["POST"])]), port))
        await wait_until_listening(port)
        async with httpx2.AsyncClient() as http:
            response = await http.post(f"http://[::1]:{port}/work")
        self.assertEqual((response.status_code, finished), (202, []))
        serving.cancel()
        async with asyncio.timeout(10):
            await asyncio.gather(serving, return_exceptions=True)
        self.assertTrue(serving.cancelled())
        self.assertEqual(finished, ["work"])
        self.assertFalse(await is_listening(port))
