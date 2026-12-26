"""The WebSockets: who may open one, and the life of its resource."""

import asyncio
import contextlib
import json
import typing as t
import unittest

from ingots.puer import Factory, Slot
from starlette.exceptions import HTTPException
from starlette.websockets import WebSocketDisconnect

from ingot_starlette import StarletteProject
from ingot_starlette.starlette import StarletteUnit, StarletteWebSocketsUnit
from ingot_starlette.starlette.websockets import (
    BaseStarletteWebSocketResource,
    StarletteWebSocketRoute,
)
from ingot_starlette.starlette.websockets.guards import is_origin_allowed

from ..serving import TIMEOUT, WebSocketClient, create_runner, serving

if t.TYPE_CHECKING:
    from collections.abc import Iterator

    from starlette.routing import BaseRoute
    from starlette.types import ASGIApp, Message


class NotSaidError(HTTPException):
    """Told by the policy of its base."""


class RoomResource(BaseStarletteWebSocketResource):
    """Does what its query, then each message, tells; the project keeps its steps."""

    project: "RoomProject"

    @t.override
    async def _open(self) -> None:
        self.received: list[object] = []
        self.project.steps.append("open")
        await self._do(self.websocket.query_params.get("open"))

    @t.override
    async def _receive(self, message: t.Any) -> None:
        self.received.append(message)
        await self._do(message)
        if message not in ("leave", "swallow"):
            await self.send(self.received)

    @t.override
    async def _close(self) -> None:
        await asyncio.sleep(0.05)  # its project is there still, by both ways
        assert self.websocket.app.project is self.project
        self.project.steps.append("close")

    @t.override
    def _get_subprotocol(self) -> str | None:
        return "room.v1"

    async def _do(self, what: object) -> None:
        match what:
            case "refuse":
                raise HTTPException(409, "The room is full")
            case "break":
                raise ValueError("a secret")
            case "tell":
                await self.send_problem(NotSaidError(409, "Not said"))
            case "leave":
                await self.websocket.close()
            case "swallow":
                for _ in range(2):  # the second one fails alike
                    with contextlib.suppress(WebSocketDisconnect):
                        await self.send("swallow")
            case "answer":
                try:
                    await self.send("answer")
                except WebSocketDisconnect as error:
                    await self.send_problem(error)
            case "other":
                raise WebSocketDisconnect(1006)  # as a send to another one gone
            case "late":  # it meets its fault once the client is gone
                with contextlib.suppress(WebSocketDisconnect):
                    await self.send("late")
                raise ValueError("a secret")
            case "wait":
                self.project.waiting.set()
                await asyncio.Event().wait()


class RoomWebSocketsUnit(StarletteWebSocketsUnit):
    room = Factory(RoomResource)

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield StarletteWebSocketRoute("/room", self.room)

    @t.override
    def _iter_origins(self) -> "Iterator[str]":
        yield "https://app.example.com"


class RoomStarletteUnit(StarletteUnit):
    ws = Slot(RoomWebSocketsUnit)


class RoomProject(StarletteProject):
    starlette = Slot(RoomStarletteUnit)

    def __init__(self) -> None:
        super().__init__()
        self.steps: list[str] = []
        self.waiting = asyncio.Event()

    @t.override
    async def _shut_down(self) -> None:
        self.steps.append("shut down")
        await super()._shut_down()


ACCEPT: t.Final = {
    "type": "websocket.accept",
    "subprotocol": "room.v1",
    "headers": [],
}


class GoneWebSocketClient(WebSocketClient):
    """Its client is gone: what is sent from a type on fails, as uvicorn's."""

    def __init__(self, app: "ASGIApp", path: str, since: str, query: str = "") -> None:
        async def app_of_gone(scope: t.Any, receive: t.Any, send: t.Any) -> None:
            is_gone = False

            async def send_gone(message: "Message") -> None:
                nonlocal is_gone
                is_gone = is_gone or message["type"] == since
                if is_gone:
                    raise OSError("the client is gone")
                await send(message)

            await app(scope, receive, send_gone)

        super().__init__(app_of_gone, path, query=query)


class OriginsTestCase(unittest.IsolatedAsyncioTestCase):
    def test_is_origin_allowed(self) -> None:
        for origin, host, expected in (
            (None, "a.com", True),  # not a browser
            ("https://a.com", "a.com", True),
            ("https://a.com:8443", "a.com:8443", True),
            ("https://ok.com", "a.com", True),
            ("https://b.com", "a.com", False),
            ("https://evil-a.com", "a.com", False),
            ("https://a.com.evil.com", "a.com", False),
            ("https://sub.ok.com", "a.com", False),
            ("https://a.com:8443", "a.com", False),
            ("https://a.com", None, False),
            ("http://[", "a.com", False),  # not a URL
            ("null", "a.com", False),  # a page of a sandbox, of a file
        ):
            with self.subTest(origin=origin, host=host):
                self.assertIs(
                    is_origin_allowed(origin, host, {"https://ok.com"}), expected
                )

    async def test_a_websocket_of_another_site_is_refused(self) -> None:
        runner = create_runner(RoomProject)
        async with serving(runner):
            for origin, answer in (
                ("https://evil.example.com", 403),
                ("https://app.example.com", None),
                ("http://testserver", None),
            ):
                with self.subTest(origin):
                    ws = WebSocketClient(runner, "/ws/room", headers={"origin": origin})
                    self.assertEqual((await ws.receive()).get("status"), answer)
                    ws.leave()
                    await ws.wait_served()

    async def test_a_request_of_http_is_told_to_upgrade(self) -> None:
        async with serving(create_runner(RoomProject)) as client:
            response = await client.get("/ws/room")
        self.assertEqual(response.status_code, 426)
        self.assertEqual(response.headers["upgrade"], "websocket")
        self.assertEqual(response.headers["content-type"], "application/problem+json")


class ResourceTestCase(unittest.IsolatedAsyncioTestCase):
    @t.override
    async def asyncSetUp(self) -> None:
        self.runner = create_runner(RoomProject)
        await self.enterAsyncContext(serving(self.runner))
        self.project = t.cast(RoomProject, self.runner.project)

    async def test_each_connection_has_a_resource_of_its_own(self) -> None:
        first = WebSocketClient(self.runner, "/ws/room")
        second = WebSocketClient(self.runner, "/ws/room")
        for ws, message in ((first, 1), (second, 2)):
            self.assertEqual(await ws.receive(), ACCEPT)
            ws.send(str(message))
            self.assertEqual((await ws.receive())["text"], f"[{message}]")
        first.leave()
        await first.wait_served()
        self.assertEqual(self.project.steps, ["open", "open", "close"])
        self.assertTrue(first.is_silent())  # no close of a client gone
        second.leave()
        await second.wait_served()

    async def test_a_failure_to_open_refuses_it_before_the_accept(self) -> None:
        ws = WebSocketClient(self.runner, "/ws/room", query="open=refuse")
        start, body = await ws.receive(), await ws.receive()
        self.assertEqual(start["type"], "websocket.http.response.start")
        self.assertEqual(start["status"], 409)
        self.assertEqual(json.loads(body["body"])["title"], "The room is full")
        await ws.wait_served()
        self.assertEqual(self.project.steps, ["open", "close"])

    async def test_a_failure_of_a_message_closes_it_by_its_problem(self) -> None:
        for text, status, title in (
            ('"refuse"', 409, "The room is full"),
            ('"break"', 500, "Internal Server Error"),
            ("not json", 400, "a message is not JSON"),
            ("[" * 1_000_000, 400, "a message is not JSON"),
            (b"1", 400, "a message is not JSON"),
        ):
            with self.subTest(text[:20]):
                self.project.steps.clear()
                ws = WebSocketClient(self.runner, "/ws/room")
                self.assertEqual(await ws.receive(), ACCEPT)
                ws.send(text)
                problem = {"type": "about:blank", "status": status, "title": title}
                self.assertEqual(
                    json.loads((await ws.receive())["text"]), {"problem": problem}
                )
                self.assertEqual(
                    await ws.receive(),
                    {"type": "websocket.close", "code": 4000 + status, "reason": ""},
                )
                await ws.wait_served()
                self.assertEqual(self.project.steps, ["open", "close"])

    async def test_a_problem_told_is_logged_and_keeps_the_connection(self) -> None:
        ws = WebSocketClient(self.runner, "/ws/room")
        self.assertEqual(await ws.receive(), ACCEPT)
        with self.assertLogs("ingot_starlette", "INFO") as logs:
            ws.send('"tell"')
            told = json.loads((await ws.receive())["text"])
        self.assertEqual(told["problem"]["title"], "Not said")
        self.assertIn("WS /ws/room: NotSaidError", logs.output[0])
        self.assertEqual((await ws.receive())["text"], '["tell"]')
        ws.leave()
        await ws.wait_served()

    async def test_a_cancel_closes_it_as_going_away(self) -> None:
        ws = WebSocketClient(self.runner, "/ws/room")
        self.assertEqual(await ws.receive(), ACCEPT)
        ws.send('"wait"')
        await self.cancel(ws)
        self.assertEqual(
            await ws.receive(), {"type": "websocket.close", "code": 1001, "reason": ""}
        )
        self.assertEqual(self.project.steps, ["open", "close"])

    async def test_a_client_gone_is_no_fault_of_the_server(self) -> None:
        for since, query, text in (
            ("websocket.accept", "", None),
            ("websocket.http.response.start", "open=refuse", None),
            ("websocket.send", "", "1"),
            ("websocket.send", "", '"refuse"'),
            ("websocket.send", "", '"answer"'),
            ("websocket.close", "", '"refuse"'),
        ):
            with self.subTest(since=since, text=text):
                self.project.steps.clear()
                ws = GoneWebSocketClient(self.runner, "/ws/room", since, query)
                if text is not None:
                    ws.send(text)
                with self.assertNoLogs("ingot_starlette", "ERROR"):
                    await ws.wait_served()
                self.assertEqual(self.project.steps, ["open", "close"])

    async def test_no_message_is_read_once_it_is_closed_or_its_client_gone(
        self,
    ) -> None:
        for since, first in (("", '"leave"'), ("websocket.send", '"swallow"')):
            with self.subTest(first):
                ws = GoneWebSocketClient(self.runner, "/ws/room", since)
                with self.assertNoLogs("ingot_starlette", "ERROR"):
                    ws.send(first)
                    ws.send('"break"')
                    await ws.wait_served()

    async def test_another_client_gone_is_a_fault_told_to_this_one(self) -> None:
        ws = WebSocketClient(self.runner, "/ws/room")
        self.assertEqual(await ws.receive(), ACCEPT)
        with self.assertLogs("ingot_starlette", "ERROR"):
            ws.send('"other"')
            problem = json.loads((await ws.receive())["text"])["problem"]
            await ws.wait_served()
        self.assertEqual(problem["status"], 500)
        self.assertEqual((await ws.receive())["code"], 4500)

    async def test_a_fault_in_debug_is_still_a_problem(self) -> None:
        self.runner.debug = True
        ws = WebSocketClient(self.runner, "/ws/room")
        self.assertEqual(await ws.receive(), ACCEPT)
        ws.send('"break"')
        self.assertNotIn("a secret", (await ws.receive())["text"])
        await ws.wait_served()

    async def test_a_fault_met_by_a_client_gone_is_logged_once(self) -> None:
        for text in ('"break"', '"late"'):
            with self.subTest(text):
                ws = GoneWebSocketClient(self.runner, "/ws/room", "websocket.send")
                ws.send(text)
                with self.assertLogs("ingot_starlette", "ERROR") as logs:
                    await ws.wait_served()
                self.assertEqual(len(logs.records), 1)
                self.assertIn("a secret", logs.output[0])

    async def test_a_cancel_of_a_client_gone_stays_a_cancel(self) -> None:
        ws = GoneWebSocketClient(self.runner, "/ws/room", "websocket.close")
        ws.send('"wait"')
        with self.assertNoLogs("ingot_starlette", "ERROR"):
            await self.cancel(ws)

    async def test_a_cancel_before_the_accept_sends_nothing(self) -> None:
        ws = WebSocketClient(self.runner, "/ws/room", query="open=wait")
        await self.cancel(ws)
        self.assertTrue(ws.is_silent())
        self.assertEqual(self.project.steps, ["open", "close"])

    async def cancel(self, ws: WebSocketClient) -> None:
        async with asyncio.timeout(TIMEOUT):
            await self.project.waiting.wait()
        ws.task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await ws.wait_served()


class ShutdownTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_websocket_cancelled_closes_before_its_project_is_shut_down(
        self,
    ) -> None:
        runner = create_runner(RoomProject)
        async with serving(runner):
            project = t.cast(RoomProject, runner.project)
            ws = WebSocketClient(runner, "/ws/room")
            ws.send('"wait"')
            async with asyncio.timeout(TIMEOUT):
                await project.waiting.wait()
            ws.task.cancel()  # as uvicorn: the shutdown does not wait for it
        self.assertEqual(project.steps, ["open", "close", "shut down"])
        with self.assertRaises(asyncio.CancelledError):
            await ws.wait_served()
