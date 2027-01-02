"""The metrics for Prometheus by a route of the application."""

import asyncio
import pathlib
import subprocess
import sys
import threading
import typing as t
import unittest
from collections.abc import Iterable, Iterator

from ingot_otel import OTelProject, OTelUnit
from ingot_otel.contrib.prometheus import OTelPrometheusExporter
from ingots.defaults.operations import (
    BaseOperation,
    Caller,
    OperationMetadata,
    OperationsOwner,
    Permissions,
)
from ingots.puer import Factory, Slot, Unit
from prometheus_client.core import GaugeMetricFamily
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route

from ingot_starlette import StarletteProject
from ingot_starlette.contrib.otel import StarletteOTelUnit
from ingot_starlette.contrib.prometheus import (
    StarlettePrometheusEndpoint,
    StarlettePrometheusPagesUnit,
)
from ingot_starlette.runner import StarletteRunner
from ingot_starlette.starlette import StarletteApiUnit

import tests
from ..serving import create_runner, serving
from .test_otel import ShopLoggingUnit, ShopSettingsUnit

if t.TYPE_CHECKING:
    from starlette.routing import BaseRoute

ROOT_DIR = pathlib.Path(tests.__file__).parent.parent
ROOT: t.Final = Caller(uid="root", is_root=True)
OPENMETRICS = "application/openmetrics-text"


class PingOperation(BaseOperation[None, str]):
    @t.override
    def _get_permissions(self) -> Permissions:
        return Permissions()

    @t.override
    async def _run(self, parameters: None, metadata: OperationMetadata) -> str:
        return "pong"


class ShopUnit(OperationsOwner, Unit):
    op_ping = Factory(PingOperation)


class PullOTelUnit(OTelUnit):
    metrics_exporter = Slot(OTelPrometheusExporter)


class OwnPagesUnit(StarlettePrometheusPagesUnit):
    """Routes of its own after those of the base, one taking any path."""

    async def hello(self, request: Request) -> Response:
        return PlainTextResponse("hello")

    async def anything(self, request: Request) -> Response:
        return PlainTextResponse("own")

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield from super()._iter_routes()
        yield Route("/hello", self.hello)
        yield Route("/{path:path}", self.anything)


class MetricsApiUnit(StarletteApiUnit):
    metrics = Slot(StarlettePrometheusEndpoint)

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield from self.metrics.get_routes()


class PagesStarletteUnit(StarletteOTelUnit):
    pages = Slot(StarlettePrometheusPagesUnit)


class OwnPagesStarletteUnit(StarletteOTelUnit):
    pages = Slot(OwnPagesUnit)


class ApiStarletteUnit(StarletteOTelUnit):
    api = Slot(MetricsApiUnit)


class BaseProject(StarletteProject, OTelProject):
    settings = Slot(ShopSettingsUnit)
    logging = Slot(ShopLoggingUnit)
    shop = Slot(ShopUnit)


class PulledProject(BaseProject):
    otel = Slot(PullOTelUnit)
    starlette = Slot(PagesStarletteUnit)


class OwnPagesProject(BaseProject):
    otel = Slot(PullOTelUnit)
    starlette = Slot(OwnPagesStarletteUnit)


class ApiProject(BaseProject):
    otel = Slot(PullOTelUnit)
    starlette = Slot(ApiStarletteUnit)


class PushedProject(BaseProject):
    """Its metrics go elsewhere: the unit of OpenTelemetry as it is."""

    otel = Slot(OTelUnit)
    starlette = Slot(PagesStarletteUnit)


async def ping(runner: StarletteRunner) -> None:
    project = t.cast(PulledProject, runner.project)
    metadata = project.operations.create_metadata(caller=ROOT)
    await project.operations.run(project.shop.op_ping, None, metadata)


class PagesTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_the_metrics_tell_the_operations_and_the_requests(self) -> None:
        runner = create_runner(PulledProject)
        async with serving(runner) as client:
            await ping(runner)
            await client.get("/nowhere")

            response = await client.get("/metrics")

        self.assertEqual(response.status_code, 200)
        self.assertIn("ingots_operation_duration_seconds_count", response.text)
        self.assertIn("http_server_request_duration_seconds_count", response.text)
        self.assertTrue(response.headers["content-type"].startswith("text/plain"))

    async def test_the_type_is_that_of_the_format_the_accept_asks_for(self) -> None:
        runner = create_runner(PulledProject)
        async with serving(runner) as client:
            response = await client.get("/metrics", headers={"accept": OPENMETRICS})
            plain = await client.get("/metrics", headers={"accept": "text/plain"})

        self.assertTrue(response.headers["content-type"].startswith(OPENMETRICS))
        self.assertTrue(response.text.rstrip().endswith("# EOF"))
        self.assertTrue(plain.headers["content-type"].startswith("text/plain"))
        self.assertNotIn("# EOF", plain.text)

    async def test_another_method_is_not_allowed(self) -> None:
        async with serving(create_runner(PulledProject)) as client:
            for method in ("POST", "PUT", "DELETE"):
                with self.subTest(method):
                    response = await client.request(method, "/metrics")
                    self.assertEqual(response.status_code, 405)

    async def test_routes_of_a_subclass_after_super_leave_the_metrics_theirs(
        self,
    ) -> None:
        runner = create_runner(OwnPagesProject)
        async with serving(runner) as client:
            await ping(runner)
            metrics = await client.get("/metrics")
            hello = await client.get("/hello")
            other = await client.get("/anything/at/all")

        self.assertEqual(metrics.status_code, 200)
        self.assertNotEqual(metrics.text, "own")
        self.assertIn("ingots_operation_duration_seconds_count", metrics.text)
        self.assertEqual((hello.text, other.text), ("hello", "own"))

    async def test_an_endpoint_in_the_slot_of_the_api_is_under_its_path(self) -> None:
        runner = create_runner(ApiProject)
        async with serving(runner) as client:
            await ping(runner)
            response = await client.get("/api/metrics")
            root = await client.get("/metrics")

        self.assertEqual(response.status_code, 200)
        self.assertIn("ingots_operation_duration_seconds_count", response.text)
        self.assertEqual(root.status_code, 404)


class PushedTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_project_whose_metrics_are_pushed_fails_to_start(self) -> None:
        with self.assertRaises(TypeError) as caught:
            async with serving(create_runner(PushedProject)):
                pass

        self.assertIn("metrics_exporter", str(caught.exception))

    def test_its_commands_run(self) -> None:
        done = subprocess.run(
            [sys.executable, "-m", "tests.contrib.process_command", "settings", "list"],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            timeout=60,
        )

        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("STARLETTE_", done.stdout)


class SlowCollector:
    """Waits in its collection until released, telling that it is there."""

    def __init__(self) -> None:
        self.entered = threading.Event()
        self.release = threading.Event()

    def describe(self) -> list[t.Any]:
        return []

    def collect(self) -> Iterable[GaugeMetricFamily]:
        self.entered.set()
        self.release.wait(3)
        yield GaugeMetricFamily("slow", "slow", value=1)


class EncodingTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_a_slow_encoding_holds_no_other_request(self) -> None:
        runner = create_runner(PulledProject)
        slow = SlowCollector()
        async with serving(runner) as client:
            project = t.cast(PulledProject, runner.project)
            exporter = OTelPrometheusExporter.get_from(project)
            exporter.registry.register(slow)
            scrape = asyncio.ensure_future(client.get("/metrics"))
            try:
                async with asyncio.timeout(5):
                    await asyncio.to_thread(slow.entered.wait, 5)
                other = await client.get("/nowhere")
                self.assertFalse(scrape.done(), "the scrape held the loop")
                self.assertEqual(other.status_code, 404)
            finally:
                slow.release.set()
            response = await scrape
            self.assertIn("slow 1.0", response.text)
