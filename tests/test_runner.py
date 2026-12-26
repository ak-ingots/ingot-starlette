"""The runner: the application of Starlette, the project inside."""

import asyncio
import os
import typing as t
import unittest
from unittest import mock

import httpx
import uvicorn
from ingots.puer import ProjectState, Slot, UserError
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response
from starlette.routing import Route, Router

from ingot_starlette import StarletteProject
from ingot_starlette.starlette import StarletteApiUnit, StarletteUnit

from .serving import TIMEOUT, create_runner, serving

if t.TYPE_CHECKING:
    from collections.abc import Iterator

    from starlette.routing import BaseRoute
    from starlette.types import ASGIApp, Message, Receive, Scope, Send


class PassedMiddleware:
    """Tells itself in the responses it passes: the innermost comes first."""

    def __init__(self, app: "ASGIApp", name: str) -> None:
        self.app = app
        self.name = name.encode()

    async def __call__(self, scope: "Scope", receive: "Receive", send: "Send") -> None:
        async def send_passed(message: "Message") -> None:
            if message["type"] == "http.response.start":
                message["headers"].append((b"x-passed", self.name))
            await send(message)

        await self.app(scope, receive, send_passed)


class ShopApiUnit(StarletteApiUnit):
    async def answer_slowly(self, request: Request) -> Response:
        request.app.project.started.set()
        await request.app.project.released.wait()
        return PlainTextResponse(self.project.state.name)

    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield Route("/slow", self.answer_slowly)
        yield Route("/fail", fail)

    @t.override
    def _iter_middleware(self) -> "Iterator[Middleware]":
        yield Middleware(PassedMiddleware, "api")


class ShopStarletteUnit(StarletteUnit):
    api = Slot(ShopApiUnit)

    @t.override
    def _iter_middleware(self) -> "Iterator[Middleware]":
        yield Middleware(PassedMiddleware, "project")


class ShopProject(StarletteProject):
    starlette = Slot(ShopStarletteUnit)

    def __init__(self) -> None:
        super().__init__()
        self.started = asyncio.Event()
        self.released = asyncio.Event()


async def say_hello(request: Request) -> Response:
    return PlainTextResponse("hello")


async def refuse(request: Request) -> Response:
    raise HTTPException(418)


async def fail(request: Request) -> Response:
    raise ValueError("a secret")


async def handle_refusal(request: Request, error: Exception) -> Response:
    return PlainTextResponse("by the application", status_code=400)


class LifespanTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_the_project_runs_from_the_startup_to_the_shutdown(self) -> None:
        runner = create_runner(ShopProject)
        with self.assertRaisesRegex(RuntimeError, "no project is running"):
            await runner({"type": "http"}, mock.AsyncMock(), mock.AsyncMock())
        async with serving(runner):
            project = runner.project
            self.assertIsInstance(project, ShopProject)
            self.assertIs(project.state, ProjectState.ACTIVE)
        self.assertIs(project.state, ProjectState.SHUT_DOWN)
        with self.assertRaisesRegex(RuntimeError, "no project is running"):
            runner.project

    async def test_a_project_not_configured_is_shut_down_its_error_told(self) -> None:
        for error, has_traceback in (
            (UserError("no such file"), False),
            (ValueError("a fault"), True),
        ):
            projects: list[StarletteProject] = []

            class FailingProject(StarletteProject):
                @t.override
                async def _configure(self) -> None:
                    projects.append(self)
                    raise error

            with self.subTest(error=error):
                with (
                    self.assertLogs("ingot_starlette.runner", "ERROR") as logs,
                    self.assertRaisesRegex(type(error), str(error)),
                ):
                    async with serving(create_runner(FailingProject)):
                        self.fail("started")
                self.assertIs(projects[0].state, ProjectState.SHUT_DOWN)
                self.assertIn(str(error), logs.output[0])
                self.assertEqual(bool(logs.records[0].exc_info), has_traceback)

    async def test_a_start_failed_after_the_configuring_shuts_down(self) -> None:
        projects: list[StarletteProject] = []

        class BrokenUnit(StarletteUnit):
            @t.override
            def _iter_middleware(self) -> t.Any:
                raise TypeError("a rule not transcoded")

        class BrokenProject(StarletteProject):
            starlette = Slot(BrokenUnit)

            @t.override
            async def _configure(self) -> None:
                await super()._configure()
                projects.append(self)

        with (
            self.assertLogs("ingot_starlette.runner", "ERROR") as logs,
            self.assertRaises(TypeError),
        ):
            async with serving(create_runner(BrokenProject)):
                self.fail("started")
        self.assertIn("a rule not transcoded", logs.output[0])
        self.assertIs(projects[0].state, ProjectState.SHUT_DOWN)

    async def test_a_call_that_does_not_end_does_not_keep_the_shutdown(self) -> None:
        runner = create_runner(ShopProject)
        scope = {"type": "http", "method": "GET", "path": "/api/slow", "headers": []}
        send = mock.AsyncMock()
        with (
            mock.patch("ingot_starlette.runner._CANCELLED_TIMEOUT", 0.01),
            self.assertLogs("ingot_starlette.runner", "WARNING") as logs,
        ):
            async with serving(runner):
                project = t.cast(ShopProject, runner.project)
                call = asyncio.ensure_future(runner(scope, mock.AsyncMock(), send))
                async with asyncio.timeout(TIMEOUT):
                    await project.started.wait()
        self.assertIn("calls still running: 1", logs.output[0])
        self.assertIs(project.state, ProjectState.SHUT_DOWN)
        call.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await call

    async def test_a_failed_shutdown_is_logged_the_server_stopping(self) -> None:
        class StuckProject(StarletteProject):
            @t.override
            async def _shut_down(self) -> None:
                raise RuntimeError("stuck")

        with self.assertLogs("ingot_starlette.runner", "ERROR") as logs:
            async with serving(create_runner(StuckProject)):
                pass
        self.assertIn("RuntimeError: stuck", logs.output[0])

    async def test_a_server_stopping_waits_for_a_request_then_shuts_down(self) -> None:
        runner = create_runner(ShopProject)
        config = uvicorn.Config(
            runner, host="127.0.0.1", port=0, lifespan="on", log_config=None
        )
        server = uvicorn.Server(config)
        async with asyncio.timeout(2 * TIMEOUT), asyncio.TaskGroup() as tasks:
            tasks.create_task(server.serve())
            while not server.started:
                await asyncio.sleep(0.01)
            project = t.cast(ShopProject, runner.project)
            port = server.servers[0].sockets[0].getsockname()[1]
            async with httpx.AsyncClient() as client:
                request = tasks.create_task(
                    client.get(f"http://127.0.0.1:{port}/api/slow")
                )
                await project.started.wait()
                server.should_exit = True
                while server.servers[0].is_serving():
                    await asyncio.sleep(0.01)
                project.released.set()
                self.assertEqual((await request).text, "ACTIVE")
        self.assertIs(project.state, ProjectState.SHUT_DOWN)


class StarletteTestCase(unittest.IsolatedAsyncioTestCase):
    """What the application is given as Starlette's, beside the project's."""

    async def test_its_routes_middleware_and_handlers_stay(self) -> None:
        runner = create_runner(ShopProject)
        runner.add_route("/api/hello", say_hello)
        runner.add_route("/refused", refuse)
        runner.mount("/old", Router([Route("/", say_hello)]))
        runner.add_middleware(PassedMiddleware, "application")
        runner.add_exception_handler(HTTPException, handle_refusal)
        for lifespan in (1, 2):
            with self.subTest(lifespan=lifespan):
                async with serving(runner) as client:
                    # before the project's: /api is its mount
                    self.assertEqual((await client.get("/api/hello")).text, "hello")
                    self.assertEqual((await client.get("/old/")).text, "hello")
                    response = await client.get("/refused")
                    self.assertEqual(response.text, "by the application")
                    # inside a subtree, its own; its middleware sees the errors
                    response = await client.get("/api/nope")
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(
                        response.headers.get_list("x-passed"),
                        ["api", "project", "application"],
                    )

    async def test_a_fault_of_a_subtree_is_a_problem_or_a_traceback_in_debug(
        self,
    ) -> None:
        for is_debug in ("off", "on"):
            configs = {"STARLETTE_IS_DEBUG": is_debug}
            with self.subTest(is_debug):
                async with serving(create_runner(ShopProject, **configs)) as client:
                    fault = await client.get("/api/fail")
                    missing = await client.get("/api/nope")
                self.assertEqual(fault.status_code, 500)
                self.assertEqual("a secret" in fault.text, is_debug == "on")
                self.assertEqual("Traceback" in fault.text, is_debug == "on")
                self.assertEqual(missing.json()["status"], 404)

    async def test_a_fault_of_its_route_is_a_page_or_a_traceback_in_debug(self) -> None:
        given, plain = create_runner(ShopProject), create_runner(ShopProject)
        given.debug = True
        for runner in (given, plain):
            runner.add_route("/fail", fail)
        for name, runner, config, is_debug in (
            ("given", given, "off", True),
            ("by default", plain, "off", False),
            ("by the config of its next lifespan", plain, "on", True),
        ):
            env = {"INGOT_STARLETTE_IS_DEBUG": config}
            with self.subTest(name), mock.patch.dict(os.environ, env):
                async with serving(runner) as client:
                    response = await client.get("/fail")
                self.assertEqual(response.status_code, 500)
                self.assertEqual("a secret" in response.text, is_debug)
                self.assertEqual("Traceback" in response.text, is_debug)
                page = "<h1>Internal Server Error</h1>"
                self.assertEqual(page in response.text, not is_debug)
