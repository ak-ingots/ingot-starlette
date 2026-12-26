"""The application of examples/demo: what the table of its project tells."""

import json
import os
import typing as t
import unittest
from unittest import mock

from asgi import app

from .serving import WebSocketClient, create_runner, serving
from project import EchoProject


class DemoTestCase(unittest.IsolatedAsyncioTestCase):
    @t.override
    async def asyncSetUp(self) -> None:
        self.runner = create_runner(EchoProject)
        self.client = await self.enterAsyncContext(serving(self.runner))

    async def open(self, path: str) -> WebSocketClient:
        ws = WebSocketClient(self.runner, path)
        self.addAsyncCleanup(ws.wait_served)
        self.addCleanup(ws.leave)
        self.assertEqual((await ws.receive())["type"], "websocket.accept")
        return ws

    async def test_the_api_echoes_or_fails(self) -> None:
        origin = {"origin": "https://echo.example.com"}
        response = await self.client.post(
            "/api/echo", json={"text": "hi"}, headers=origin
        )
        self.assertEqual(response.json(), {"text": "hi"})
        self.assertEqual(
            response.headers["access-control-allow-origin"], origin["origin"]
        )
        response = await self.client.get("/api/echo/there")
        self.assertEqual(response.json(), {"text": "there"})
        response = await self.client.post("/api/fail", json={"text": "hi"})
        self.assertEqual(
            response.json(),
            {
                "type": "https://echo.example.com/problems/echo-failed",
                "status": 409,
                "title": "The echo failed",
                "detail": "the echo of 'hi' failed, as asked",
                "text": "hi",
            },
        )

    async def test_the_ticks_are_lines_a_failure_the_last(self) -> None:
        for query, status, ticks, problem in (
            ("count=3", 200, [1, 2, 3], None),
            ("count=5&fail_at=3", 200, [1, 2], 409),
            ("count=-1", 200, [], None),
            ("fail_at=1", 409, [], None),  # before the first: the response
        ):
            with self.subTest(query):
                response = await self.client.get(f"/api/ticks?interval=0&{query}")
                self.assertEqual(response.status_code, status)
                if status != 200:
                    self.assertEqual(response.json()["title"], "The echo failed")
                    continue
                lines = [json.loads(line) for line in response.text.splitlines()]
                if problem:
                    self.assertEqual(lines.pop()["problem"]["status"], problem)
                self.assertEqual(lines, [{"tick": tick} for tick in ticks])

    async def test_the_form_of_the_page_echoes_or_fails(self) -> None:
        response = await self.client.post("/echo", data={"text": "hi <b>"})
        self.assertEqual(response.status_code, 303)
        page = await self.client.get(response.headers["location"])
        self.assertIn("<output>hi &lt;b&gt;</output>", page.text)
        response = await self.client.post("/fail", data={"text": "hi"})
        self.assertEqual(response.status_code, 409)
        self.assertIn("<h1>The echo failed</h1>", response.text)

    async def test_the_page_of_the_websocket_opens_the_stream(self) -> None:
        self.assertIn('href="/socket"', (await self.client.get("/")).text)
        page = await self.client.get("/socket")
        self.assertIn("${location.host}/ws/stream", page.text)

    async def test_the_stream_echoes_and_closes_on_a_failure(self) -> None:
        ws = await self.open("/ws/stream")
        ws.send('{"text": "hi"}')
        self.assertEqual(json.loads((await ws.receive())["text"]), {"text": "hi"})
        ws.send('{"text": "fail"}')
        problem = json.loads((await ws.receive())["text"])["problem"]
        self.assertEqual(problem["status"], 409)
        self.assertEqual((await ws.receive())["code"], 4409)

    async def test_the_chat_echoes_beside_its_ticks_and_survives_a_failure(
        self,
    ) -> None:
        ws = await self.open("/ws/chat")
        ws.send('{"op": "ticks", "interval": 0.001}')
        self.assertEqual(json.loads((await ws.receive())["text"]), {"tick": 1})
        ws.send('{"op": "echo", "text": "hi"}')
        while (message := json.loads((await ws.receive())["text"])) != {"echo": "hi"}:
            self.assertIn("tick", message)
        with self.assertLogs("echo.operations", "INFO") as logs:
            ws.send('{"op": "ticks", "interval": 0, "fail_at": 1}')
            while "problem" not in message:
                message = json.loads((await ws.receive())["text"])
        self.assertIn("closed at", logs.output[0])  # the first ticks, replaced
        ws.send('{"op": "echo", "text": "still"}')
        self.assertEqual(json.loads((await ws.receive())["text"]), {"echo": "still"})

    async def test_the_ticks_of_a_client_gone_are_closed(self) -> None:
        ws = WebSocketClient(self.runner, "/ws/chat")
        self.assertEqual((await ws.receive())["type"], "websocket.accept")
        ws.send('{"op": "ticks", "interval": 0.001}')
        await ws.receive()
        with self.assertLogs("echo.operations", "INFO") as logs:
            ws.leave()
            await ws.wait_served()
        self.assertIn("closed at", logs.output[0])


class AsgiTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_function_and_a_router_of_starlette_stay_beside(self) -> None:
        # the logging of the process is left to the run of the tests
        self.enterContext(mock.patch.dict(os.environ, APP_IS_CONFIGURE_LOGGING="off"))
        async with serving(app) as client:
            self.assertEqual((await client.get("/version")).text, "EchoProject 1.0")
            self.assertEqual((await client.get("/health/")).text, "ok")
