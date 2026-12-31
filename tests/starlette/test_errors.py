"""The errors: an exception, its problem, its form, its line of the log."""

import typing as t
import unittest

from ingots.defaults.operations import (
    Caller,
    OperationPermissionsError,
    Permissions,
)
from ingots.puer import Slot
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from ingot_starlette import StarletteProject
from ingot_starlette.starlette import (
    StarletteApiUnit,
    StarlettePagesUnit,
    StarletteUnit,
)
from ingot_starlette.starlette.errors import (
    BaseStaticStarletteErrorPolicy,
    StarletteErrorsUnit,
    StarletteHtmlProblemRenderer,
    StarletteProblem,
    encode_problem,
)

from ..serving import create_runner, serving

if t.TYPE_CHECKING:
    from collections.abc import Iterator

    from starlette.requests import HTTPConnection
    from starlette.routing import BaseRoute
    from starlette.types import Message


class ShopError(Exception):
    pass


class SoldOutError(ShopError):
    pass


class ShopErrorPolicy(BaseStaticStarletteErrorPolicy):
    EXCEPTION = ShopError
    STATUS = 409
    TYPE = "https://shop.example.com/problems/shop"
    TITLE = "Shop <failed>"

    @t.override
    def _get_extensions(self, error: Exception) -> t.Mapping[str, object]:
        return {"class": type(error).__name__}


class ShopErrorsUnit(StarletteErrorsUnit):
    shop = Slot(ShopErrorPolicy)


ERRORS: "t.Final[dict[str, Exception]]" = {
    "sold-out": SoldOutError("no <more>"),
    "untold": ShopError(),
    "fault": ValueError("a secret"),
    "refused": OperationPermissionsError.for_caller(
        Caller(uid="mallory"), "run-1", Permissions({})
    ),
    "busy": HTTPException(503, "Busy <now>", headers={"retry-after": "7"}),
}


async def fail(request: Request) -> Response:
    raise ERRORS[request.path_params["name"]]


async def read(request: Request) -> Response:
    return Response(await request.body())


class ShopApiUnit(StarletteApiUnit):
    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield Route("/{name}", fail)
        yield Route("/read/all", read, methods=["POST"])


class ShopPagesUnit(StarlettePagesUnit):
    @t.override
    def _iter_routes(self) -> "Iterator[BaseRoute]":
        yield Route("/{name}", fail)


class ShopStarletteUnit(StarletteUnit):
    errors = Slot(ShopErrorsUnit)
    api = Slot(ShopApiUnit)
    pages = Slot(ShopPagesUnit)


class ShopProject(StarletteProject):
    starlette = Slot(ShopStarletteUnit)


class ResponsesTestCase(unittest.IsolatedAsyncioTestCase):
    async def test_an_exception_is_a_problem_of_json_in_the_api(self) -> None:
        shop = {"type": "https://shop.example.com/problems/shop", "status": 409}
        async with serving(create_runner(ShopProject)) as client:
            for name, problem in (
                (
                    "sold-out",  # by the policy of its base
                    {
                        **shop,
                        "title": "Shop <failed>",
                        "detail": "no <more>",
                        "class": "SoldOutError",
                    },
                ),
                ("untold", {**shop, "title": "Shop <failed>", "class": "ShopError"}),
                (
                    "fault",  # its text kept from the client
                    {
                        "type": "about:blank",
                        "status": 500,
                        "title": "Internal Server Error",
                    },
                ),
                (
                    "refused",  # the caller and the operation kept from it
                    {"type": "about:blank", "status": 403, "title": "Forbidden"},
                ),
                ("busy", {"type": "about:blank", "status": 503, "title": "Busy <now>"}),
            ):
                with self.subTest(name):
                    response = await client.get(f"/api/{name}")
                    self.assertEqual(response.json(), problem)
                    self.assertEqual(response.status_code, problem["status"])
                    self.assertEqual(
                        response.headers["content-type"], "application/problem+json"
                    )
        self.assertEqual(response.headers["retry-after"], "7")

    async def test_an_exception_is_a_page_in_the_pages_its_text_escaped(self) -> None:
        async with serving(create_runner(ShopProject)) as client:
            for name, status, body in (
                (
                    "sold-out",
                    409,
                    "<h1>Shop &lt;failed&gt;</h1><p>no &lt;more&gt;</p>",
                ),
                ("fault", 500, "<h1>Internal Server Error</h1>"),
                ("busy", 503, "<h1>Busy &lt;now&gt;</h1>"),
            ):
                with self.subTest(name):
                    response = await client.get(f"/{name}")
                    self.assertEqual(response.status_code, status)
                    self.assertEqual(
                        response.headers["content-type"], "text/html; charset=utf-8"
                    )
                    self.assertIn(f"<body>{body}</body>", response.text)
        self.assertEqual(response.headers["retry-after"], "7")

    async def test_a_page_of_the_application_takes_the_request(self) -> None:
        class LinkingRenderer(StarletteHtmlProblemRenderer):
            @t.override
            def _render_page(
                self, problem: StarletteProblem, connection: "HTTPConnection"
            ) -> str:
                return f"{problem.status} at {connection.url}"

        class LinkingPagesUnit(ShopPagesUnit):
            renderer = Slot(LinkingRenderer)

        class LinkingStarletteUnit(ShopStarletteUnit):
            pages = Slot(LinkingPagesUnit)

        class LinkingProject(ShopProject):
            starlette = Slot(LinkingStarletteUnit)

        async with serving(create_runner(LinkingProject)) as client:
            response = await client.get("/busy")
        self.assertEqual(response.text, "503 at http://testserver/busy")

    async def test_a_failure_is_logged_a_fault_with_its_traceback(self) -> None:
        async with serving(create_runner(ShopProject)) as client:
            for name, level, has_traceback in (
                ("sold-out", "INFO", False),
                ("refused", "INFO", False),
                ("fault", "ERROR", True),
            ):
                with self.subTest(name):
                    with self.assertLogs("ingot_starlette", "INFO") as logs:
                        # what a query holds, a token, is not for the logs
                        response = await client.get(f"/api/{name}?token=hidden")
                    (record,) = logs.records
                    self.assertEqual(record.levelname, level)
                    self.assertEqual(bool(record.exc_info), has_traceback)
                    self.assertTrue(
                        record.getMessage().startswith(
                            f"GET /api/{name}: {ERRORS[name]!r}, {response.status_code}"
                        )
                    )
                    self.assertNotIn("hidden", record.getMessage())

    async def test_a_client_gone_in_its_body_is_no_fault(self) -> None:
        async def receive() -> "Message":
            return {"type": "http.disconnect"}

        sent: list["Message"] = []

        async def send(message: "Message") -> None:
            sent.append(message)

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/read/all",
            "headers": [],
            "query_string": b"",
        }
        runner = create_runner(ShopProject)
        async with serving(runner):
            with self.assertLogs("ingot_starlette", "INFO") as logs:
                await runner(scope, receive, send)
        self.assertEqual([record.levelname for record in logs.records], ["INFO"])
        self.assertEqual(sent[0]["status"], 499)

    async def test_a_fault_in_debug_is_a_traceback_logged_once(self) -> None:
        async def handle(request: Request, error: Exception) -> Response:
            return Response(status_code=418)

        runner = create_runner(ShopProject, STARLETTE_IS_DEBUG="on")
        # of the routes of the application alone, in debug as out of it
        runner.add_exception_handler(ValueError, handle)
        async with serving(runner) as client:
            for path in ("/api/fault", "/fault"):
                with self.subTest(path):
                    with self.assertLogs("ingot_starlette", "ERROR") as logs:
                        response = await client.get(path)
                    self.assertEqual(len(logs.records), 1)
                    self.assertEqual(response.status_code, 500)
                    self.assertIn("Traceback", response.text)
            response = await client.get("/api/sold-out")
        self.assertEqual(response.status_code, 409)


class PoliciesTestCase(unittest.TestCase):
    def test_an_exception_has_one_policy(self) -> None:
        class OtherPolicy(BaseStaticStarletteErrorPolicy):
            EXCEPTION = ShopError
            STATUS = 410

        with self.assertRaisesRegex(TypeError, "ShopError has both shop and other"):

            class TwiceErrorsUnit(ShopErrorsUnit):
                other = Slot(OtherPolicy)

    def test_a_problem_of_no_title_nor_detail(self) -> None:
        self.assertEqual(
            encode_problem(StarletteProblem(status=418)),
            {"type": "about:blank", "status": 418},
        )
