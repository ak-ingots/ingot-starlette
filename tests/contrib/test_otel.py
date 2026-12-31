"""The duration of the requests told to OpenTelemetry."""

import asyncio
import contextlib
import logging
import typing as t
import unittest

from ingot_otel import OTelProject, OTelUnit
from ingot_otel.logging import OTelLoggingUnit
from ingot_otel.settings import OTelConfigs, OTelSettingsUnit
from ingots.puer import Slot
from opentelemetry.sdk.metrics.export import InMemoryMetricReader, MetricReader
from starlette.applications import Starlette
from starlette.background import BackgroundTask
from starlette.middleware import Middleware
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Host, Mount, Route, Router, WebSocketRoute

from ingot_starlette import StarletteProject
from ingot_starlette.contrib.otel import StarletteOTelConfigs, StarletteOTelUnit
from ingot_starlette.contrib.otel.middleware import _iter_templates
from ingot_starlette.logging import StarletteLoggingUnit
from ingot_starlette.settings import StarletteSettingsUnit
from ingot_starlette.starlette import StarletteApiUnit, StarletteWebSocketsUnit

from ..serving import TIMEOUT, WebSocketClient, create_runner, serving

if t.TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterable, Iterator

    from starlette.requests import Request
    from starlette.routing import BaseRoute
    from starlette.types import ASGIApp, Message, Receive, Scope, Send
    from starlette.websockets import WebSocket

    from ingot_starlette.runner import StarletteRunner

ORDER = "/api/shops/{shop}/orders/{uid}"


class OrdersApiUnit(StarletteApiUnit):
    def __init__(self) -> None:
        super().__init__()
        self.waiting = asyncio.Event()

    async def get(self, request: "Request") -> Response:
        match request.path_params["uid"]:
            case "boom":
                raise RuntimeError("the secret of the server")
            case "wait":
                self.waiting.set()
                await asyncio.sleep(TIMEOUT)
            case "late":
                return JSONResponse(1, background=BackgroundTask(asyncio.sleep, 0.3))
            case "broken":
                return JSONResponse(1, background=BackgroundTask(self.fail))
            case "torn":
                return StreamingResponse(self.tear())
        return JSONResponse(1)

    async def fail(self) -> None:
        raise RuntimeError("after the response")

    async def tear(self) -> "AsyncIterator[bytes]":
        yield b"1"
        raise RuntimeError("in the response")

    async def get_inner(self, request: "Request") -> Response:
        return JSONResponse(1)

    async def get_file(self, request: "Request") -> Response:
        return FileResponse(__file__, background=BackgroundTask(self.fail_late))

    async def fail_late(self) -> None:
        await asyncio.sleep(0.3)
        await self.fail()

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        order = Route("/orders/{uid}", self.get, methods=["GET"])
        yield Mount("/shops/{shop}", routes=[order])
        inner = Route("/in/{x}", self.get_inner)
        yield Mount("/inner/{t}", app=Starlette(routes=[inner]))
        yield Route("/file", self.get_file)


class EchoWebSocketsUnit(StarletteWebSocketsUnit):
    async def echo(self, websocket: "WebSocket") -> None:
        await websocket.accept()
        await websocket.close()

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield WebSocketRoute("/echo", self.echo)


class TeapotMiddleware:
    """Of the application: answers one path itself, fails another."""

    def __init__(self, app: "ASGIApp") -> None:
        self._app = app

    async def __call__(self, scope: "Scope", receive: "Receive", send: "Send") -> None:
        match scope["path"]:
            case "/teapot":
                await Response(status_code=418)(scope, receive, send)
            case "/fault":
                raise LookupError("of a middleware")
            case _:
                await self._app(scope, receive, send)


class ShopStarletteUnit(StarletteOTelUnit):
    api = Slot(OrdersApiUnit)
    ws = Slot(EchoWebSocketsUnit)

    @t.override
    def _iter_middleware(self) -> "Iterator[Middleware]":
        yield from super()._iter_middleware()
        yield Middleware(TeapotMiddleware)


class ReadOTelUnit(OTelUnit):
    def __init__(self) -> None:
        super().__init__()
        self.reader = InMemoryMetricReader()

    @t.override
    def _iter_metric_readers(self) -> "Iterable[MetricReader]":
        yield self.reader


class ShopConfigs(StarletteOTelConfigs, OTelConfigs):
    pass


class ShopSettingsUnit(StarletteSettingsUnit, OTelSettingsUnit):
    configs = Slot(ShopConfigs)


class ShopLoggingUnit(StarletteLoggingUnit, OTelLoggingUnit):
    project: "ShopProject"


class ShopProject(StarletteProject, OTelProject):
    settings = Slot(ShopSettingsUnit)
    logging = Slot(ShopLoggingUnit)
    starlette = Slot(ShopStarletteUnit)
    otel = Slot(ReadOTelUnit)


def get_points(runner: "StarletteRunner") -> list[t.Any]:
    project = t.cast(ShopProject, runner.project)
    data: t.Any = project.otel.reader.get_metrics_data()
    return [
        point
        for resource in (data.resource_metrics if data else ())
        for scope in resource.scope_metrics
        for metric in scope.metrics
        if (metric.name, metric.unit) == ("http.server.request.duration", "s")
        for point in metric.data.data_points
    ]


def attrs(
    status: int | None, route: str | None = ORDER, **more: str
) -> dict[str, t.Any]:
    told: dict[str, t.Any] = {
        "http.request.method": more.pop("method", "GET"),
        "url.scheme": "http",
    }
    if route is not None:
        told["http.route"] = route
    if status is not None:
        told["http.response.status_code"] = status
    if "error" in more:
        told["error.type"] = more["error"]
    return told


class DurationTestCase(unittest.IsolatedAsyncioTestCase):
    @t.override
    def setUp(self) -> None:
        logging.disable(logging.CRITICAL)  # the faults the tests make
        self.addCleanup(logging.disable, logging.NOTSET)

    async def test_a_request_is_told_by_its_method_route_and_status(self) -> None:
        for name, method, path, expected in (
            ("ok", "GET", "/api/shops/1/orders/2", attrs(200)),
            ("a fault", "GET", "/api/shops/1/orders/boom", attrs(500, error="500")),
            ("not allowed", "POST", "/api/shops/1/orders/2", attrs(405, method="POST")),
            ("no path", "GET", "/api/nope", attrs(404, None)),
            ("no page", "GET", "/wp-admin", attrs(404, None)),
            ("a method made up", "BREW", "/x", attrs(404, None, method="_OTHER")),
            ("a middleware", "GET", "/teapot", attrs(418, None)),
            (
                "a middleware failed",
                "GET",
                "/fault",
                attrs(500, None, error="LookupError"),
            ),
        ):
            with self.subTest(name):
                runner = create_runner(ShopProject)
                async with serving(runner) as client:
                    response = await client.request(method, path)
                    [point] = get_points(runner)
                self.assertEqual(dict(point.attributes), expected)
                status = expected["http.response.status_code"]
                self.assertEqual(response.status_code, status)
                self.assertEqual(point.count, 1)

    async def test_the_requests_of_a_route_are_one_series(self) -> None:
        runner = create_runner(ShopProject)
        async with serving(runner) as client:
            for uid in range(5):
                await client.get(f"/api/shops/{uid}/orders/{uid}")
            [point] = get_points(runner)
        self.assertEqual(point.count, 5)

    async def test_the_scheme_is_told(self) -> None:
        runner = create_runner(ShopProject)
        async with serving(runner) as client:
            await client.get("https://testserver/api/shops/1/orders/2")
            [point] = get_points(runner)
        self.assertEqual(point.attributes["url.scheme"], "https")

    async def test_the_background_is_neither_timed_nor_told(self) -> None:
        for uid in ("late", "broken"):
            with self.subTest(uid):
                runner = create_runner(ShopProject)
                async with serving(runner) as client:
                    await client.get(f"/api/shops/1/orders/{uid}")
                    [point] = get_points(runner)
                self.assertEqual(dict(point.attributes), attrs(200))
                self.assertLess(point.sum, 0.2)

    async def test_a_mounted_application_loses_no_route(self) -> None:
        runner = create_runner(ShopProject)
        async with serving(runner) as client:
            await client.get("/api/inner/7/in/1")
            await client.get("/api/shops/1/orders/2")
            routes = [
                point.attributes.get("http.route") for point in get_points(runner)
            ]
        self.assertCountEqual(routes, ["/api/inner/{t}/in/{x}", ORDER])

    async def test_a_file_the_server_sends_ends_the_response(self) -> None:
        runner = create_runner(ShopProject)
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": "/api/file",
            "raw_path": b"/api/file",
            "root_path": "",
            "query_string": b"",
            "headers": [],
            "extensions": {"http.response.pathsend": {}},
        }
        sent: "list[Message]" = []

        async def receive() -> "Message":
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message: "Message") -> None:
            sent.append(message)

        async with serving(runner):
            with contextlib.suppress(Exception):
                async with asyncio.timeout(TIMEOUT):
                    await runner(scope, receive, send)
            [point] = get_points(runner)
        self.assertEqual(sent[-1]["type"], "http.response.pathsend")
        self.assertEqual(dict(point.attributes), attrs(200, "/api/file"))
        self.assertLess(point.sum, 0.2)

    async def test_a_response_torn_is_told_by_its_status_and_the_error(self) -> None:
        runner = create_runner(ShopProject)
        async with serving(runner) as client:
            with contextlib.suppress(Exception):
                await client.get("/api/shops/1/orders/torn")
            [point] = get_points(runner)
        self.assertEqual(point.attributes["http.response.status_code"], 200)
        self.assertIn("error.type", point.attributes)
        self.assertEqual(point.count, 1)

    async def test_a_request_cancelled_has_no_status_and_no_error(self) -> None:
        runner = create_runner(ShopProject)
        async with serving(runner) as client:
            call = asyncio.ensure_future(client.get("/api/shops/1/orders/wait"))
            project = t.cast(ShopProject, runner.project)
            async with asyncio.timeout(TIMEOUT):
                await project.starlette.api.waiting.wait()
            call.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await call
            [point] = get_points(runner)
        self.assertEqual(dict(point.attributes), attrs(None))

    async def test_a_websocket_is_not_told(self) -> None:
        runner = create_runner(ShopProject)
        async with serving(runner):
            ws = WebSocketClient(runner, "/ws/echo")
            self.assertEqual((await ws.receive())["type"], "websocket.accept")
            async with asyncio.timeout(TIMEOUT):
                await ws.task
            self.assertEqual(get_points(runner), [])

    async def test_the_buckets_are_of_the_config(self) -> None:
        for configs, expected in (
            ({}, StarletteOTelConfigs.STARLETTE_OTEL_DURATION_BUCKETS.default),
            ({"STARLETTE_OTEL_DURATION_BUCKETS": "0.1,1"}, (0.1, 1.0)),
        ):
            with self.subTest(configs=configs):
                runner = create_runner(ShopProject, **configs)
                async with serving(runner) as client:
                    await client.get("/api/shops/1/orders/2")
                    [point] = get_points(runner)
                self.assertEqual(tuple(point.explicit_bounds), expected)


class TemplatesTestCase(unittest.TestCase):
    def test_the_template_of_a_route_holds_those_of_its_mounts(self) -> None:
        async def get(request: "Request") -> Response:
            raise NotImplementedError

        async def ws(websocket: "WebSocket") -> None:
            raise NotImplementedError

        routes = [
            Route("/a", get),
            Mount(
                "/b/{b}",
                routes=[Route("/c", get), Mount("", routes=[Route("/d", get)])],
            ),
            Host(
                "api.example.com",
                Router([Mount("/e", routes=[Route("/f", get)])]),
            ),
            WebSocketRoute("/g", ws),
        ]
        self.assertEqual(
            [template for _, template in _iter_templates(routes)],
            ["/a", "/b/{b}/c", "/b/{b}/d", "/e/f"],
        )
