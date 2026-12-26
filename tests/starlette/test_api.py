"""The API: JSON, and JSON alone, both ways."""

import typing as t
import unittest

from ingots.puer import Slot
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from ingot_starlette import StarletteProject
from ingot_starlette.starlette import StarletteApiUnit, StarletteUnit
from ingot_starlette.starlette.api.guards import accepts_json, is_json

from ..serving import WebSocketClient, create_runner, serving

if t.TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator

    from starlette.routing import BaseRoute


class SizeApiUnit(StarletteApiUnit):
    async def measure(self, request: Request) -> Response:
        return JSONResponse(len(await request.body()))

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield Route("/size", self.measure, methods=["POST"])


class SizeStarletteUnit(StarletteUnit):
    api = Slot(SizeApiUnit)


class SizeProject(StarletteProject):
    starlette = Slot(SizeStarletteUnit)


async def stream_body() -> "AsyncIterator[bytes]":
    """Sent in chunks, of no ``Content-Length``."""
    yield b"[]"


class GuardTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_request_not_of_json_is_refused_by_a_problem(self) -> None:
        json, form = {"content-type": "application/json"}, {"content-type": "a/form"}
        async with serving(create_runner(SizeProject)) as client:
            for name, content, headers, status in (
                ("json", b"[]", json, 200),
                ("json in chunks", stream_body(), json, 200),
                ("no body", b"", {}, 200),
                ("no body, its type told", b"", form, 200),
                ("another type", b"[]", form, 415),
                ("another type in chunks", stream_body(), form, 415),
                ("no type", b"[]", {}, 415),
                ("json taken", b"[]", {**json, "accept": "text/html, */*"}, 200),
                ("json not taken", b"[]", {**json, "accept": "text/html"}, 406),
            ):
                with self.subTest(name):
                    response = await client.post(
                        "/api/size", content=content, headers=headers
                    )
                    self.assertEqual(response.status_code, status)
                    if status != 200:
                        self.assertEqual(
                            response.headers["content-type"], "application/problem+json"
                        )

    async def test_a_websocket_is_not_found(self) -> None:
        runner = create_runner(SizeProject)
        async with serving(runner):
            ws = WebSocketClient(runner, "/api/size")
            self.assertEqual((await ws.receive())["status"], 404)

    def test_accepts_json(self) -> None:
        for accept, expected in (
            (None, True),
            ("", True),
            ("*/*", True),
            ("application/*", True),
            ("Application/JSON; charset=utf-8", True),
            ("application/problem+json", True),
            ("text/html, application/json;q=0.1", True),
            ("text/html", False),
            ("application/json;q=0", False),
            ("application/json;q=nope", False),
            ("*/*;q=0", False),
            # the most specific range tells, wherever it is
            ("application/json;q=0, */*", True),  # a problem is JSON still
            ("*/*, application/*;q=0", False),
            ("application/*;q=0, */*", False),
        ):
            with self.subTest(accept=accept):
                self.assertIs(accepts_json(accept), expected)

    def test_is_json(self) -> None:
        for content_type, expected in (
            ("application/json", True),
            ("Application/JSON; charset=utf-8", True),
            ("application/merge-patch+json", True),
            ("application/x-www-form-urlencoded", False),
            ("text/json", False),
            ("model/gltf+json", False),
            ("", False),
        ):
            with self.subTest(content_type=content_type):
                self.assertIs(is_json(content_type), expected)
